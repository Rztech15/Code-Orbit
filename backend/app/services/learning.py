"""Learning queries and actions. Students only ever see published content."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError, not_found
from app.models.assessment import Quiz
from app.models.identity import Profile
from app.models.learning import Chapter, Course, LearningPath, Lesson, Module
from app.models.platform import Subscription
from app.models.progress import Bookmark, Enrollment, UserProgress
from app.services import learning_logic as logic


def _now() -> datetime:
    return datetime.now(UTC)


# ---- Catalog (public) ----


def list_paths(db: Session) -> list[LearningPath]:
    return list(
        db.scalars(
            select(LearningPath).where(LearningPath.status == "published").order_by(LearningPath.sort_order)
        )
    )


def search_courses(
    db: Session,
    *,
    path_slug: str | None,
    level: str | None,
    q: str | None,
    is_free: bool | None,
    page: int,
    page_size: int,
) -> tuple[list[Course], int]:
    stmt = select(Course).where(Course.status == "published")
    if path_slug:
        stmt = stmt.join(LearningPath, Course.learning_path_id == LearningPath.id).where(
            LearningPath.slug == path_slug, LearningPath.status == "published"
        )
    if level:
        stmt = stmt.where(Course.level == level)
    if is_free is not None:
        stmt = stmt.where(Course.is_free.is_(is_free))
    if q and q.strip():
        like = f"%{logic.escape_like(q.strip())}%"
        stmt = stmt.where(Course.title.ilike(like, escape="\\") | Course.description.ilike(like, escape="\\"))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(stmt.order_by(Course.title).offset((page - 1) * page_size).limit(page_size))
    return list(items), total


def get_published_course_by_slug(db: Session, slug: str) -> Course:
    course = db.scalar(
        select(Course)
        .where(Course.slug == slug, Course.status == "published")
        .options(selectinload(Course.modules).selectinload(Module.chapters).selectinload(Chapter.lessons))
    )
    if course is None:
        raise not_found("Course not found")
    return course


def published_outline(course: Course) -> list[dict]:
    """Modules > chapters > lessons, published only, in order. No lesson content."""
    outline = []
    for module in course.modules:
        if module.status != "published":
            continue
        chapters = []
        for chapter in module.chapters:
            if chapter.status != "published":
                continue
            lessons = [
                {"id": l.id, "title": l.title, "slug": l.slug, "estimated_minutes": l.estimated_minutes}
                for l in chapter.lessons
                if l.status == "published"
            ]
            chapters.append({"id": chapter.id, "title": chapter.title, "lessons": lessons})
        outline.append({"id": module.id, "title": module.title, "description": module.description, "chapters": chapters})
    return outline


def published_quizzes(db: Session, course_id: uuid.UUID) -> list[dict]:
    """Published quizzes of a course, oldest first. Titles only; questions are never exposed here."""
    rows = db.execute(
        select(Quiz.id, Quiz.title, Quiz.lesson_id)
        .where(Quiz.course_id == course_id, Quiz.status == "published")
        .order_by(Quiz.created_at, Quiz.id)
    ).all()
    return [{"id": r.id, "title": r.title, "lesson_id": r.lesson_id} for r in rows]


# ---- Ordered lessons of a course ----


def ordered_published_lesson_ids(db: Session, course_id: uuid.UUID) -> list[uuid.UUID]:
    rows = db.execute(
        select(Lesson.id)
        .join(Chapter, Lesson.chapter_id == Chapter.id)
        .join(Module, Chapter.module_id == Module.id)
        .where(
            Module.course_id == course_id,
            Module.status == "published",
            Chapter.status == "published",
            Lesson.status == "published",
        )
        .order_by(Module.sort_order, Chapter.sort_order, Lesson.sort_order)
    )
    return [r[0] for r in rows]


def course_id_for_lesson(db: Session, lesson_id: uuid.UUID) -> uuid.UUID | None:
    """Course of a lesson that is published all the way up (lesson, chapter, module, course)."""
    return db.scalar(
        select(Module.course_id)
        .join(Chapter, Chapter.module_id == Module.id)
        .join(Lesson, Lesson.chapter_id == Chapter.id)
        .join(Course, Course.id == Module.course_id)
        .where(
            Lesson.id == lesson_id,
            Lesson.status == "published",
            Chapter.status == "published",
            Module.status == "published",
            Course.status == "published",
        )
    )


# ---- Access ----


def has_active_subscription(db: Session, user: Profile) -> bool:
    subs = db.execute(
        select(Subscription.status, Subscription.expires_at).where(
            Subscription.user_id == user.id, Subscription.status == "active"
        )
    ).all()
    now = _now()
    return any(logic.subscription_is_active(status, expires, now) for status, expires in subs)


def ensure_course_entitlement(db: Session, user: Profile, course: Course) -> None:
    if logic.can_access_course(course.is_free, has_active_subscription(db, user) if not course.is_free else False):
        return
    raise AppError(403, "premium_required", "This course needs an active Premium subscription")


def get_enrollment(db: Session, user: Profile, course_id: uuid.UUID) -> Enrollment | None:
    return db.scalar(select(Enrollment).where(Enrollment.user_id == user.id, Enrollment.course_id == course_id))


def enroll(db: Session, user: Profile, course_id: uuid.UUID) -> Enrollment:
    course = db.scalar(select(Course).where(Course.id == course_id, Course.status == "published"))
    if course is None:
        raise not_found("Course not found")
    ensure_course_entitlement(db, user, course)
    # Idempotent and safe under concurrent requests.
    db.execute(
        pg_insert(Enrollment)
        .values(id=uuid.uuid4(), user_id=user.id, course_id=course_id)
        .on_conflict_do_nothing(index_elements=["user_id", "course_id"])
    )
    db.commit()
    enrollment = get_enrollment(db, user, course_id)
    assert enrollment is not None
    return enrollment


# ---- Progress ----


def completed_lessons(db: Session, user: Profile, lesson_ids: list[uuid.UUID]) -> dict[uuid.UUID, datetime]:
    if not lesson_ids:
        return {}
    rows = db.execute(
        select(UserProgress.lesson_id, UserProgress.completed_at).where(
            UserProgress.user_id == user.id,
            UserProgress.lesson_id.in_(lesson_ids),
            UserProgress.completed_at.is_not(None),
        )
    )
    return {lesson_id: completed_at for lesson_id, completed_at in rows}


def course_progress(db: Session, user: Profile, course_id: uuid.UUID) -> dict:
    ordered = ordered_published_lesson_ids(db, course_id)
    done = completed_lessons(db, user, ordered)  # counts only lessons that are still published
    last_completed = max(done, key=done.get) if done else None
    return {
        "total_lessons": len(ordered),
        "completed_lessons": len(done),
        "percent": logic.completion_percent(len(done), len(ordered)),
        "resume_lesson_id": logic.pick_resume_lesson(ordered, set(done), last_completed),
    }


def require_lesson_access(db: Session, user: Profile, lesson_id: uuid.UUID) -> tuple[Lesson, uuid.UUID]:
    """Return (lesson, course_id) if the user is enrolled and entitled, else raise."""
    course_id = course_id_for_lesson(db, lesson_id)
    if course_id is None:
        raise not_found("Lesson not found")
    course = db.get(Course, course_id)
    if get_enrollment(db, user, course_id) is None:
        raise AppError(403, "not_enrolled", "Enroll in this course to open its lessons")
    ensure_course_entitlement(db, user, course)
    lesson = db.scalar(
        select(Lesson).where(Lesson.id == lesson_id).options(selectinload(Lesson.examples), selectinload(Lesson.resources))
    )
    if lesson is None:
        raise not_found("Lesson not found")
    return lesson, course_id


def mark_complete(db: Session, user: Profile, lesson_id: uuid.UUID) -> dict:
    _, course_id = require_lesson_access(db, user, lesson_id)
    stmt = pg_insert(UserProgress).values(
        id=uuid.uuid4(), user_id=user.id, lesson_id=lesson_id, completed_at=_now()
    )
    # Keep the first completion time if it was already completed.
    stmt = stmt.on_conflict_do_update(
        index_elements=["user_id", "lesson_id"],
        set_={"completed_at": func.coalesce(UserProgress.completed_at, stmt.excluded.completed_at)},
    )
    db.execute(stmt)
    db.flush()

    progress = course_progress(db, user, course_id)
    enrollment = get_enrollment(db, user, course_id)
    if enrollment is not None and progress["total_lessons"] > 0:
        finished = progress["completed_lessons"] >= progress["total_lessons"]
        if finished and enrollment.completed_at is None:
            enrollment.completed_at = _now()
        elif not finished and enrollment.completed_at is not None:
            enrollment.completed_at = None  # new lessons were published after completion
    db.commit()
    return progress


def save_position(db: Session, user: Profile, lesson_id: uuid.UUID, position: int) -> None:
    require_lesson_access(db, user, lesson_id)
    stmt = pg_insert(UserProgress).values(id=uuid.uuid4(), user_id=user.id, lesson_id=lesson_id, last_position=position)
    stmt = stmt.on_conflict_do_update(
        index_elements=["user_id", "lesson_id"], set_={"last_position": stmt.excluded.last_position}
    )
    db.execute(stmt)
    db.commit()


# ---- Bookmarks ----


def add_bookmark(db: Session, user: Profile, lesson_id: uuid.UUID) -> None:
    require_lesson_access(db, user, lesson_id)
    db.execute(
        pg_insert(Bookmark)
        .values(id=uuid.uuid4(), user_id=user.id, lesson_id=lesson_id)
        .on_conflict_do_nothing(index_elements=["user_id", "lesson_id"])
    )
    db.commit()


def remove_bookmark(db: Session, user: Profile, lesson_id: uuid.UUID) -> None:
    bookmark = db.scalar(select(Bookmark).where(Bookmark.user_id == user.id, Bookmark.lesson_id == lesson_id))
    if bookmark is not None:
        db.delete(bookmark)
        db.commit()


def list_bookmarks(db: Session, user: Profile) -> list[dict]:
    rows = db.execute(
        select(Lesson.id, Lesson.title, Course.slug, Course.title)
        .join(Bookmark, Bookmark.lesson_id == Lesson.id)
        .join(Chapter, Lesson.chapter_id == Chapter.id)
        .join(Module, Chapter.module_id == Module.id)
        .join(Course, Module.course_id == Course.id)
        .where(
            Bookmark.user_id == user.id,
            Lesson.status == "published",
            Chapter.status == "published",
            Module.status == "published",
            Course.status == "published",
        )
        .order_by(Bookmark.created_at.desc())
    )
    return [
        {"lesson_id": lid, "lesson_title": lt, "course_slug": cs, "course_title": ct} for lid, lt, cs, ct in rows
    ]


# ---- Student dashboard (real data only) ----


def my_enrollments(db: Session, user: Profile) -> list[dict]:
    rows = db.execute(
        select(Enrollment, Course)
        .join(Course, Course.id == Enrollment.course_id)
        .where(Enrollment.user_id == user.id, Course.status == "published")
        .order_by(Enrollment.enrolled_at.desc())
    ).all()
    result = []
    for enrollment, course in rows:
        result.append(
            {
                "course_id": course.id,
                "slug": course.slug,
                "title": course.title,
                "level": course.level,
                "enrolled_at": enrollment.enrolled_at,
                "completed_at": enrollment.completed_at,
                **course_progress(db, user, course.id),
            }
        )
    return result


def dashboard(db: Session, user: Profile) -> dict:
    enrollments = my_enrollments(db, user)
    days = {
        d
        for (d,) in db.execute(
            select(func.date(func.timezone("UTC", UserProgress.completed_at))).where(
                UserProgress.user_id == user.id, UserProgress.completed_at.is_not(None)
            )
        )
    }
    total_completed = db.scalar(
        select(func.count())
        .select_from(UserProgress)
        .where(UserProgress.user_id == user.id, UserProgress.completed_at.is_not(None))
    )
    from app.services.assessment import quiz_summary  # local import: assessment imports this module

    return {
        "enrollments": enrollments,
        "completed_lessons_total": total_completed or 0,
        "streak_days": logic.compute_streak(days, _now().date()),
        "quiz_summary": quiz_summary(db, user),
    }
