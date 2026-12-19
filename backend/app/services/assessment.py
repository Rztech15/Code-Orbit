"""Quiz attempts for students: start, submit, review, history. Grading happens only here, on the server."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError, not_found
from app.models.assessment import Question, Quiz, QuizAttempt
from app.models.identity import Profile
from app.models.learning import Course
from app.services import assessment_logic as logic
from app.services import learning as learning_svc

MAX_ANSWER_LENGTH = 2000


def _now() -> datetime:
    return datetime.now(UTC)


def _load_quiz(db: Session, quiz_id: uuid.UUID, *, published_only: bool) -> Quiz | None:
    stmt = (
        select(Quiz)
        .where(Quiz.id == quiz_id)
        .options(selectinload(Quiz.questions).selectinload(Question.options))
    )
    if published_only:
        stmt = stmt.where(Quiz.status == "published")
    return db.scalar(stmt)


def require_quiz_access(db: Session, user: Profile, quiz_id: uuid.UUID) -> Quiz:
    """Published quiz in a published course the student is enrolled in and entitled to."""
    quiz = _load_quiz(db, quiz_id, published_only=True)
    if quiz is None:
        raise not_found("Quiz not found")
    course = db.scalar(select(Course).where(Course.id == quiz.course_id, Course.status == "published"))
    if course is None:
        raise not_found("Quiz not found")
    if learning_svc.get_enrollment(db, user, course.id) is None:
        raise AppError(403, "not_enrolled", "Enroll in this course to take its quizzes")
    learning_svc.ensure_course_entitlement(db, user, course)
    return quiz


def _gradable(questions: list[Question]) -> list[logic.GradableQuestion]:
    return [
        logic.GradableQuestion(
            id=str(q.id),
            type=q.type,
            points=q.points,
            option_ids=frozenset(str(o.id) for o in q.options),
            correct_option_ids=frozenset(str(o.id) for o in q.options if o.is_correct),
            accepted_answers=q.accepted_answers,
        )
        for q in questions
    ]


def _max_score(quiz: Quiz) -> int:
    return sum(q.points for q in quiz.questions)


def _submitted_count(db: Session, user: Profile, quiz_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(QuizAttempt)
            .where(
                QuizAttempt.user_id == user.id,
                QuizAttempt.quiz_id == quiz_id,
                QuizAttempt.submitted_at.is_not(None),
            )
        )
        or 0
    )


def _close_expired(attempt: QuizAttempt, quiz: Quiz) -> None:
    """An attempt that ran out of time counts as used, with a score of zero."""
    attempt.submitted_at = _now()
    attempt.score = 0
    attempt.max_score = _max_score(quiz)
    attempt.passed = False
    attempt.answers = {"given": {}, "results": [], "expired": True}


def quiz_info(db: Session, user: Profile, quiz_id: uuid.UUID) -> dict:
    quiz = require_quiz_access(db, user, quiz_id)
    used = _submitted_count(db, user, quiz.id)
    best = db.execute(
        select(QuizAttempt.score, QuizAttempt.max_score).where(
            QuizAttempt.user_id == user.id, QuizAttempt.quiz_id == quiz.id, QuizAttempt.submitted_at.is_not(None)
        )
    ).all()
    best_percent = max((logic.percent(s or 0, m or 0) for s, m in best), default=None)
    return {
        "id": quiz.id,
        "title": quiz.title,
        "question_count": len(quiz.questions),
        "time_limit_seconds": quiz.time_limit_seconds,
        "max_attempts": quiz.max_attempts,
        "attempts_used": used,
        "attempts_left": logic.attempts_left(quiz.max_attempts, used),
        "pass_percent": quiz.pass_score,
        "best_percent": best_percent,
    }


def start_attempt(db: Session, user: Profile, quiz_id: uuid.UUID) -> tuple[Quiz, QuizAttempt]:
    quiz = require_quiz_access(db, user, quiz_id)
    if not quiz.questions:
        raise AppError(409, "quiz_empty", "This quiz has no questions yet")

    # Serialize this student's starts so two tabs cannot slip past the attempt limit.
    db.execute(select(Profile.id).where(Profile.id == user.id).with_for_update())

    now = _now()
    open_attempt = db.scalar(
        select(QuizAttempt)
        .where(
            QuizAttempt.user_id == user.id, QuizAttempt.quiz_id == quiz.id, QuizAttempt.submitted_at.is_(None)
        )
        .order_by(QuizAttempt.started_at.desc())
    )
    if open_attempt is not None:
        deadline = logic.attempt_deadline(open_attempt.started_at, quiz.time_limit_seconds)
        if logic.is_past_deadline(now, deadline):
            _close_expired(open_attempt, quiz)
            db.flush()
        else:
            return quiz, open_attempt  # resume instead of using up another attempt

    if logic.attempts_left(quiz.max_attempts, _submitted_count(db, user, quiz.id)) == 0:
        db.commit()  # keep the expired attempt we just closed
        raise AppError(403, "attempt_limit_reached", "You have used all attempts for this quiz")

    attempt = QuizAttempt(quiz_id=quiz.id, user_id=user.id, started_at=now, max_score=_max_score(quiz))
    db.add(attempt)
    db.commit()
    return quiz, attempt


def _clean_answers(raw: dict, quiz: Quiz) -> dict:
    """Keep only answers for this quiz's questions, with bounded sizes."""
    valid_ids = {str(q.id) for q in quiz.questions}
    cleaned: dict = {}
    for qid, value in raw.items():
        if qid not in valid_ids:
            continue
        if isinstance(value, str):
            cleaned[qid] = value[:MAX_ANSWER_LENGTH]
        elif isinstance(value, list):
            cleaned[qid] = [str(v)[:64] for v in value[:50]]
    return cleaned


def submit_attempt(db: Session, user: Profile, attempt_id: uuid.UUID, raw_answers: dict) -> dict:
    attempt = db.scalar(
        select(QuizAttempt)
        .where(QuizAttempt.id == attempt_id, QuizAttempt.user_id == user.id)
        .with_for_update()
    )
    if attempt is None:
        raise not_found("Attempt not found")
    if attempt.submitted_at is not None:
        raise AppError(409, "already_submitted", "This attempt was already submitted")

    quiz = _load_quiz(db, attempt.quiz_id, published_only=False)
    if quiz is None:
        raise not_found("Quiz not found")

    deadline = logic.attempt_deadline(attempt.started_at, quiz.time_limit_seconds)
    if logic.is_past_deadline(_now(), deadline, logic.LATE_GRACE_SECONDS):
        _close_expired(attempt, quiz)
        db.commit()
        raise AppError(409, "attempt_expired", "Time ran out before this attempt was submitted")

    answers = _clean_answers(raw_answers, quiz)
    scored = logic.score_attempt(_gradable(quiz.questions), answers)
    attempt.answers = {
        "given": answers,
        "results": [{"question_id": r.question_id, "correct": r.correct, "earned": r.earned} for r in scored.results],
    }
    attempt.score = scored.score
    attempt.max_score = scored.max_score
    attempt.passed = logic.is_passed(scored.score, scored.max_score, quiz.pass_score)
    attempt.submitted_at = _now()
    db.commit()
    return build_result(db, user, attempt, quiz)


def build_result(db: Session, user: Profile, attempt: QuizAttempt, quiz: Quiz | None = None) -> dict:
    quiz = quiz or _load_quiz(db, attempt.quiz_id, published_only=False)
    assert quiz is not None
    stored = attempt.answers or {}
    given = stored.get("given", {})
    by_question = {r["question_id"]: r for r in stored.get("results", [])}

    questions = []
    for q in quiz.questions:
        qid = str(q.id)
        res = by_question.get(qid)
        if res is None:
            continue  # question was added after this attempt
        correct_ids = [o.id for o in q.options if o.is_correct] if quiz.show_answers else None
        questions.append(
            {
                "question_id": q.id,
                "prompt": q.prompt,
                "correct": res["correct"],
                "points_earned": res["earned"],
                "points": q.points,
                "explanation": q.explanation,
                "your_answer": given.get(qid),
                "correct_option_ids": correct_ids,
                "accepted_answers": (q.accepted_answers or {}).get("answers") if (quiz.show_answers and q.type == "fill_blank") else None,
            }
        )
    score, max_score = attempt.score or 0, attempt.max_score or 0
    return {
        "attempt_id": attempt.id,
        "quiz_id": quiz.id,
        "quiz_title": quiz.title,
        "score": score,
        "max_score": max_score,
        "percent": logic.percent(score, max_score),
        "passed": bool(attempt.passed),
        "pass_percent": quiz.pass_score,
        "submitted_at": attempt.submitted_at,
        "expired": bool(stored.get("expired")),
        "attempts_left": logic.attempts_left(quiz.max_attempts, _submitted_count(db, user, quiz.id)),
        "questions": questions,
    }


def get_attempt_result(db: Session, user: Profile, attempt_id: uuid.UUID) -> dict:
    attempt = db.scalar(select(QuizAttempt).where(QuizAttempt.id == attempt_id, QuizAttempt.user_id == user.id))
    if attempt is None:
        raise not_found("Attempt not found")
    if attempt.submitted_at is None:
        raise AppError(409, "attempt_in_progress", "Submit this attempt to see results")
    return build_result(db, user, attempt)


def quiz_history(db: Session, user: Profile) -> list[dict]:
    rows = db.execute(
        select(QuizAttempt, Quiz.title)
        .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
        .where(QuizAttempt.user_id == user.id, QuizAttempt.submitted_at.is_not(None))
        .order_by(QuizAttempt.submitted_at.desc())
        .limit(200)
    ).all()
    return [
        {
            "attempt_id": a.id,
            "quiz_id": a.quiz_id,
            "quiz_title": title,
            "score": a.score or 0,
            "max_score": a.max_score or 0,
            "percent": logic.percent(a.score or 0, a.max_score or 0),
            "passed": bool(a.passed),
            "submitted_at": a.submitted_at,
        }
        for a, title in rows
    ]


def quiz_summary(db: Session, user: Profile) -> dict:
    """Real totals for the dashboard. average_percent is None until there is an attempt."""
    rows = db.execute(
        select(QuizAttempt.score, QuizAttempt.max_score, QuizAttempt.passed).where(
            QuizAttempt.user_id == user.id, QuizAttempt.submitted_at.is_not(None)
        )
    ).all()
    percents = [logic.percent(s or 0, m or 0) for s, m, _ in rows]
    return {
        "attempts": len(rows),
        "passed": sum(1 for _, _, p in rows if p),
        "average_percent": (sum(percents) // len(percents)) if percents else None,
    }
