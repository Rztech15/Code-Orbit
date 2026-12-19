"""Knowledge-based assistant: PostgreSQL full-text search over verified content. No generated text.

Order of preference: verified FAQ, knowledge articles, lessons the student can open, then a looser
"possibly related" search, and finally an honest "no answer" that saves the question for staff.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError, not_found
from app.models.assessment import HintProgress
from app.models.identity import Profile
from app.models.learning import Chapter, Course, Lesson, Module
from app.models.platform import Conversation, KnowledgeArticle, KnowledgeFaq, Message
from app.models.progress import Enrollment
from app.services import assistant_logic as logic
from app.services import execution as execution_svc
from app.services import learning as learning_svc


def _now() -> datetime:
    return datetime.now(UTC)


# ---- Search ----


def _strict(question: str):
    return func.websearch_to_tsquery("english", question)  # all words must match; safe for any input


def _loose(or_query: str):
    return func.to_tsquery("english", or_query)  # any word may match; or_query is words and pipes only


def _faq(db: Session, tsq) -> list[KnowledgeFaq]:
    rank = func.ts_rank(KnowledgeFaq.search_vector, tsq)
    return list(
        db.scalars(
            select(KnowledgeFaq)
            .where(KnowledgeFaq.status == "published", KnowledgeFaq.search_vector.op("@@")(tsq))
            .order_by(rank.desc())
            .limit(1)
        )
    )


def _articles(db: Session, tsq) -> list[KnowledgeArticle]:
    rank = func.ts_rank(KnowledgeArticle.search_vector, tsq)
    return list(
        db.scalars(
            select(KnowledgeArticle)
            .where(KnowledgeArticle.status == "published", KnowledgeArticle.search_vector.op("@@")(tsq))
            .order_by(rank.desc())
            .limit(settings.assistant_max_results)
        )
    )


def accessible_course_ids(db: Session, user: Profile) -> list[uuid.UUID]:
    """Courses whose lesson text this student may read: enrolled, published, and entitled."""
    rows = db.execute(
        select(Course.id, Course.is_free)
        .join(Enrollment, Enrollment.course_id == Course.id)
        .where(Enrollment.user_id == user.id, Course.status == "published")
    ).all()
    if not rows:
        return []
    premium = learning_svc.has_active_subscription(db, user) if any(not free for _, free in rows) else False
    return [cid for cid, free in rows if free or premium]


def _lessons(db: Session, tsq, course_ids: list[uuid.UUID]) -> list[tuple[Lesson, uuid.UUID, str]]:
    """(lesson, course_id, course_slug) for published lessons in the given courses, best first."""
    if not course_ids:
        return []
    rank = func.ts_rank(Lesson.search_vector, tsq)
    rows = db.execute(
        select(Lesson, Course.id, Course.slug)
        .join(Chapter, Lesson.chapter_id == Chapter.id)
        .join(Module, Chapter.module_id == Module.id)
        .join(Course, Module.course_id == Course.id)
        .where(
            Course.id.in_(course_ids),
            Course.status == "published",
            Module.status == "published",
            Chapter.status == "published",
            Lesson.status == "published",
            Lesson.search_vector.op("@@")(tsq),
        )
        .order_by(rank.desc())
        .limit(settings.assistant_max_results)
    ).all()
    return [(lesson, cid, slug) for lesson, cid, slug in rows]


def _lesson_source(lesson: Lesson, course_slug: str, question: str) -> dict:
    return {
        "type": "lesson", "id": lesson.id, "title": lesson.title, "lesson_id": lesson.id,
        "course_slug": course_slug, "excerpt": logic.make_excerpt(lesson.content_md, question),
    }


def find_answer(db: Session, user: Profile, question: str) -> dict:
    """Returns {kind, reply, sources, matched_type, matched_id}."""
    strict = _strict(question)
    course_ids = accessible_course_ids(db, user)

    faq = _faq(db, strict)
    if faq:
        f = faq[0]
        return {
            "kind": logic.FAQ, "reply": logic.compose_reply(logic.FAQ, [{"title": f.question, "answer": f.answer}]),
            "sources": [{"type": "faq", "id": f.id, "title": f.question, "lesson_id": None, "course_slug": None, "excerpt": None}],
            "matched_type": "faq", "matched_id": f.id,
        }

    articles = _articles(db, strict)
    if articles:
        items = [{"title": a.title, "excerpt": logic.make_excerpt(a.body_md, question)} for a in articles]
        sources = [
            {"type": "article", "id": a.id, "title": a.title, "lesson_id": a.lesson_id, "course_slug": None,
             "excerpt": i["excerpt"]}
            for a, i in zip(articles, items, strict=True)
        ]
        return {"kind": logic.ARTICLES, "reply": logic.compose_reply(logic.ARTICLES, items), "sources": sources,
                "matched_type": "article", "matched_id": articles[0].id}

    lessons = _lessons(db, strict, course_ids)
    if lessons:
        sources = [_lesson_source(l, slug, question) for l, _, slug in lessons]
        return {"kind": logic.LESSONS, "reply": logic.compose_reply(logic.LESSONS, sources), "sources": sources,
                "matched_type": "lesson", "matched_id": lessons[0][0].id}

    or_query = logic.to_or_query(question)
    if or_query:
        loose = _loose(or_query)
        related_articles = _articles(db, loose)
        related_lessons = _lessons(db, loose, course_ids)
        sources = [
            {"type": "article", "id": a.id, "title": a.title, "lesson_id": a.lesson_id, "course_slug": None,
             "excerpt": logic.make_excerpt(a.body_md, question)}
            for a in related_articles
        ] + [_lesson_source(l, slug, question) for l, _, slug in related_lessons]
        sources = sources[: settings.assistant_max_results]
        if sources:
            first = sources[0]
            return {"kind": logic.RELATED, "reply": logic.compose_reply(logic.RELATED, sources), "sources": sources,
                    "matched_type": first["type"], "matched_id": first["id"]}

    return {"kind": logic.NONE, "reply": logic.compose_reply(logic.NONE, []), "sources": [],
            "matched_type": None, "matched_id": None}


# ---- Conversations and limits ----


def _used_today(db: Session, user: Profile) -> int:
    start = _now().replace(hour=0, minute=0, second=0, microsecond=0)
    return db.scalar(
        select(func.count()).select_from(Message).join(Conversation, Conversation.id == Message.conversation_id)
        .where(Conversation.user_id == user.id, Message.role == "user", Message.created_at >= start)
    ) or 0


def remaining_today(db: Session, user: Profile) -> int:
    return logic.daily_remaining(
        _used_today(db, user), learning_svc.has_active_subscription(db, user),
        settings.assistant_free_daily, settings.assistant_premium_daily,
    )


def ask(db: Session, user: Profile, question: str, conversation_id: uuid.UUID | None) -> dict:
    problem = logic.validate_question(question)
    if problem:
        raise AppError(422, "invalid_question", problem)
    question = logic.normalize_question(question)

    # Serialize this student's questions so parallel requests cannot exceed the daily limit.
    db.execute(select(Profile.id).where(Profile.id == user.id).with_for_update())
    if remaining_today(db, user) <= 0:
        raise AppError(429, "assistant_quota", "You have used today's assistant questions. Try again tomorrow.")

    if conversation_id is not None:
        conversation = db.scalar(
            select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id)
        )
        if conversation is None:
            raise not_found("Conversation not found")
    else:
        conversation = Conversation(user_id=user.id, title=logic.title_from(question))
        db.add(conversation)
        db.flush()

    answer = find_answer(db, user, question)
    answered = answer["kind"] != logic.NONE
    db.add(Message(conversation_id=conversation.id, role="user", content=question, was_answered=answered))
    assistant_message = Message(
        conversation_id=conversation.id, role="assistant", content=answer["reply"],
        matched_source_type=answer["matched_type"], matched_source_id=answer["matched_id"], was_answered=answered,
    )
    db.add(assistant_message)
    conversation.updated_at = _now()
    db.commit()
    return {
        "conversation_id": conversation.id, "message_id": assistant_message.id, "answered": answered,
        "kind": answer["kind"], "reply": answer["reply"], "sources": answer["sources"],
        "remaining_today": remaining_today(db, user),
    }


def list_conversations(db: Session, user: Profile) -> list[Conversation]:
    return list(
        db.scalars(
            select(Conversation).where(Conversation.user_id == user.id).order_by(Conversation.updated_at.desc()).limit(50)
        )
    )


def get_conversation_messages(db: Session, user: Profile, conversation_id: uuid.UUID) -> list[Message]:
    conversation = db.scalar(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id)
    )
    if conversation is None:
        raise not_found("Conversation not found")
    return list(
        db.scalars(select(Message).where(Message.conversation_id == conversation.id).order_by(Message.created_at, Message.id))
    )


# ---- Hints ----


def next_exercise_hint(db: Session, user: Profile, exercise_id: uuid.UUID) -> dict:
    exercise = execution_svc.get_exercise_for_student(db, user, exercise_id)
    hints = [h for h in (exercise.hints or []) if isinstance(h, str) and h.strip()]
    row = db.scalar(
        select(HintProgress).where(HintProgress.user_id == user.id, HintProgress.exercise_id == exercise.id)
    )
    result = logic.next_hint(hints, row.revealed if row else 0)
    if result.hint is not None:
        stmt = pg_insert(HintProgress).values(
            id=uuid.uuid4(), user_id=user.id, exercise_id=exercise.id, revealed=result.revealed_after
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["user_id", "exercise_id"], set_={"revealed": stmt.excluded.revealed, "updated_at": _now()}
        )
        db.execute(stmt)
        db.commit()
    return {"hint": result.hint, "number": result.number, "total": result.total, "has_more": result.revealed_after < result.total}


# ---- Staff: unanswered questions ----


def unanswered_questions(db: Session, limit: int = 100) -> list[dict]:
    """Questions nobody could answer, grouped by identical text (case-insensitive), most asked first.
    No user identities are included."""
    key = func.lower(func.trim(Message.content))
    rows = db.execute(
        select(func.min(Message.content), func.count(), func.max(Message.created_at))
        .where(Message.role == "user", Message.was_answered.is_(False))
        .group_by(key)
        .order_by(func.count().desc(), func.max(Message.created_at).desc())
        .limit(limit)
    ).all()
    return [{"question": q, "times_asked": n, "last_asked_at": last} for q, n, last in rows]
