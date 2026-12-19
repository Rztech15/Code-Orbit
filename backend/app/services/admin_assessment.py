"""Authoring of quizzes, questions, exercises and test cases.

Staff only. Instructors are limited to their assigned courses (a quiz belongs to a course, an
exercise to a lesson in a course). Once students have submitted quiz attempts, grading cannot change.
"""

import uuid

from sqlalchemy import func, select

from app.core.errors import AppError, bad_request
from app.models.assessment import AnswerOption, Exercise, Question, Quiz, QuizAttempt, TestCase
from app.models.learning import Course, Lesson
from app.models.platform import CodeSubmission
from app.services import admin_logic as logic
from app.services import assessment_logic
from app.services.admin import (
    Ctx,
    _audit,
    _can_edit_course,
    _commit,
    _course_of,
    _need,
    _refuse,
)


def _invalid(problems: list[str]) -> AppError:
    return AppError(422, "validation_error", " ".join(problems))


# ---- quizzes ----


def _quiz(ctx: Ctx, quiz_id: uuid.UUID) -> Quiz:
    quiz = _need(ctx.db.get(Quiz, quiz_id))
    _can_edit_course(ctx, quiz.course_id)
    return quiz


def _has_attempts(ctx: Ctx, quiz_id: uuid.UUID) -> bool:
    return bool(ctx.db.scalar(select(func.count(QuizAttempt.id)).where(QuizAttempt.quiz_id == quiz_id)))


def _check_quiz_lesson(ctx: Ctx, course_id: uuid.UUID, lesson_id: uuid.UUID | None) -> None:
    if lesson_id is None:
        return
    lesson = ctx.db.get(Lesson, lesson_id)
    if lesson is None or _course_of(ctx.db, "lesson", lesson) != course_id:
        raise bad_request("That lesson is not in this course.")


def create_quiz(ctx: Ctx, course_id: uuid.UUID, data: dict) -> Quiz:
    course = _need(ctx.db.get(Course, course_id))
    _can_edit_course(ctx, course.id)
    _check_quiz_lesson(ctx, course.id, data.get("lesson_id"))
    quiz = Quiz(course_id=course.id, **data)
    ctx.db.add(quiz)
    ctx.db.flush()
    _audit(ctx, "create", "quiz", quiz.id, logic.make_diff(None, {k: str(v) if isinstance(v, uuid.UUID) else v for k, v in data.items()}))
    _commit(ctx)
    return quiz


def list_quizzes(ctx: Ctx, course_id: uuid.UUID) -> list[Quiz]:
    course = _need(ctx.db.get(Course, course_id))
    _can_edit_course(ctx, course.id)
    return list(ctx.db.scalars(select(Quiz).where(Quiz.course_id == course.id).order_by(Quiz.created_at)))


def get_quiz_full(ctx: Ctx, quiz_id: uuid.UUID) -> dict:
    quiz = _quiz(ctx, quiz_id)
    return {"quiz": quiz, "questions": list(quiz.questions), "has_attempts": _has_attempts(ctx, quiz.id)}


def update_quiz(ctx: Ctx, quiz_id: uuid.UUID, changes: dict) -> Quiz:
    quiz = _quiz(ctx, quiz_id)
    if "lesson_id" in changes:
        _check_quiz_lesson(ctx, quiz.course_id, changes["lesson_id"])
    before = {k: getattr(quiz, k) for k in changes}
    for k, v in changes.items():
        setattr(quiz, k, v)
    _audit(ctx, "update", "quiz", quiz.id,
           logic.make_diff({k: str(v) if isinstance(v, uuid.UUID) else v for k, v in before.items()},
                           {k: str(v) if isinstance(v, uuid.UUID) else v for k, v in changes.items()}))
    _commit(ctx)
    return quiz


def _question_view(q: Question) -> dict:
    return {"type": q.type, "prompt": q.prompt, "points": q.points,
            "options": [(o.text, o.is_correct) for o in q.options], "accepted_answers": q.accepted_answers}


def set_quiz_status(ctx: Ctx, quiz_id: uuid.UUID, publish: bool) -> dict:
    quiz = _quiz(ctx, quiz_id)
    if publish:
        blockers = logic.quiz_publish_blockers(quiz.title, quiz.pass_score, [_question_view(q) for q in quiz.questions])
        if blockers:
            raise _refuse(" ".join(blockers), 409, "not_ready")
    old = quiz.status
    quiz.status = "published" if publish else "draft"
    _audit(ctx, "publish" if publish else "unpublish", "quiz", quiz.id, logic.make_diff({"status": old}, {"status": quiz.status}))
    _commit(ctx)
    return {"id": quiz.id, "status": quiz.status, "version": None}


def delete_quiz(ctx: Ctx, quiz_id: uuid.UUID) -> None:
    quiz = _quiz(ctx, quiz_id)
    if quiz.status == "published":
        raise _refuse("Unpublish the quiz before deleting it.")
    if _has_attempts(ctx, quiz.id):
        raise _refuse("Students have taken this quiz. Keep it as a draft instead of deleting it.")
    title = quiz.title
    ctx.db.delete(quiz)
    _audit(ctx, "delete", "quiz", quiz_id, {"title": [title, None]})
    _commit(ctx)


# ---- questions ----


def _build_options(data: list[dict]) -> list[AnswerOption]:
    return [AnswerOption(text=o["text"], is_correct=o["is_correct"], sort_order=n) for n, o in enumerate(data, start=1)]


def _accepted(qtype: str, accepted: dict | None) -> dict | None:
    return accepted if qtype == "fill_blank" else None


def add_question(ctx: Ctx, quiz_id: uuid.UUID, data: dict) -> Question:
    quiz = _quiz(ctx, quiz_id)
    locked = logic.attempts_lock_violation(_has_attempts(ctx, quiz.id), {"options"})
    if locked:
        raise _refuse(locked, 409, "quiz_locked")
    accepted = _accepted(data["type"], data.get("accepted_answers"))
    problems = assessment_logic.validate_question(
        data["type"], data["prompt"], data["points"], [(o["text"], o["is_correct"]) for o in data["options"]], accepted)
    if problems:
        raise _invalid(problems)
    order = (ctx.db.scalar(select(func.max(Question.sort_order)).where(Question.quiz_id == quiz.id)) or 0) + 1
    question = Question(quiz_id=quiz.id, type=data["type"], prompt=data["prompt"], explanation=data.get("explanation"),
                        points=data["points"], sort_order=order, accepted_answers=accepted,
                        options=_build_options(data["options"]))
    ctx.db.add(question)
    ctx.db.flush()
    _audit(ctx, "create", "question", question.id, {"quiz_id": [None, str(quiz.id)], "type": [None, question.type]})
    _commit(ctx)
    return question


def _question(ctx: Ctx, question_id: uuid.UUID) -> Question:
    question = _need(ctx.db.get(Question, question_id))
    _quiz(ctx, question.quiz_id)
    return question


def update_question(ctx: Ctx, question_id: uuid.UUID, changes: dict) -> Question:
    question = _question(ctx, question_id)
    current = _question_view(question)
    new = dict(current)
    for key in ("type", "prompt", "points"):
        if key in changes:
            new[key] = changes[key]
    if "options" in changes:
        new["options"] = [(o["text"], o["is_correct"]) for o in changes["options"]]
    if "accepted_answers" in changes:
        new["accepted_answers"] = changes["accepted_answers"]
    if new["type"] != "fill_blank":
        new["accepted_answers"] = None
    elif new["type"] == "fill_blank" and "options" not in changes and current["type"] != "fill_blank":
        new["options"] = []  # switching to fill-in-the-blank drops the old options

    structural = {k for k in ("type", "points", "options", "accepted_answers") if new[k] != current[k]}
    locked = logic.attempts_lock_violation(_has_attempts(ctx, _need(ctx.db.get(Quiz, question.quiz_id)).id), structural)
    if locked:
        raise _refuse(locked, 409, "quiz_locked")
    problems = assessment_logic.validate_question(new["type"], new["prompt"], new["points"], new["options"], new["accepted_answers"])
    if problems:
        raise _invalid(problems)

    question.type, question.prompt, question.points = new["type"], new["prompt"], new["points"]
    question.accepted_answers = new["accepted_answers"]
    if "explanation" in changes:
        question.explanation = changes["explanation"]
    if new["options"] != current["options"]:  # unchanged options keep their ids, which past attempts refer to
        question.options = _build_options([{"text": t, "is_correct": c} for t, c in new["options"]])
    _audit(ctx, "update", "question", question.id,
           {**logic.make_diff({k: current[k] for k in ("type", "prompt", "points")}, {k: new[k] for k in ("type", "prompt", "points")}),
            **({"options": ["changed", "changed"]} if "options" in structural else {})})
    _commit(ctx)
    return question


def delete_question(ctx: Ctx, question_id: uuid.UUID) -> None:
    question = _question(ctx, question_id)
    if _has_attempts(ctx, question.quiz_id):
        raise _refuse(logic.attempts_lock_violation(True, {"options"}), 409, "quiz_locked")
    ctx.db.delete(question)
    _audit(ctx, "delete", "question", question_id, {"quiz_id": [str(question.quiz_id), None]})
    _commit(ctx)


def reorder_questions(ctx: Ctx, quiz_id: uuid.UUID, ids: list[uuid.UUID]) -> None:
    quiz = _quiz(ctx, quiz_id)
    items = list(quiz.questions)
    problem = logic.validate_reorder(ids, [q.id for q in items])
    if problem:
        raise bad_request(problem)
    position = {qid: n for n, qid in enumerate(ids, start=1)}
    for item in items:
        item.sort_order = position[item.id]
    _audit(ctx, "reorder", "question", quiz.id, {"order": [None, [str(i) for i in ids]]})
    _commit(ctx)


# ---- exercises ----


def _lesson_for_exercise(ctx: Ctx, lesson_id: uuid.UUID) -> Lesson:
    lesson = _need(ctx.db.get(Lesson, lesson_id))
    _can_edit_course(ctx, _course_of(ctx.db, "lesson", lesson))
    return lesson


def _exercise(ctx: Ctx, exercise_id: uuid.UUID) -> Exercise:
    exercise = _need(ctx.db.get(Exercise, exercise_id))
    if exercise.lesson_id is None:
        from app.services.admin import _require_admin

        _require_admin(ctx)
    else:
        _lesson_for_exercise(ctx, exercise.lesson_id)
    return exercise


def _check_exercise(data: dict) -> None:
    problems = []
    if "language" in data and (p := logic.validate_exercise_language(data["language"])):
        problems.append(p)
    if "hints" in data and (p := logic.validate_hints(data["hints"])):
        problems.append(p)
    if problems:
        raise _invalid(problems)


def create_exercise(ctx: Ctx, lesson_id: uuid.UUID, data: dict) -> Exercise:
    lesson = _lesson_for_exercise(ctx, lesson_id)
    _check_exercise(data)
    exercise = Exercise(lesson_id=lesson.id, **data)
    ctx.db.add(exercise)
    ctx.db.flush()
    _audit(ctx, "create", "exercise", exercise.id, {"title": [None, exercise.title], "language": [None, exercise.language]})
    _commit(ctx)
    return exercise


def list_exercises(ctx: Ctx, lesson_id: uuid.UUID) -> list[Exercise]:
    lesson = _lesson_for_exercise(ctx, lesson_id)
    return list(ctx.db.scalars(select(Exercise).where(Exercise.lesson_id == lesson.id).order_by(Exercise.created_at)))


def get_exercise(ctx: Ctx, exercise_id: uuid.UUID) -> Exercise:
    return _exercise(ctx, exercise_id)


def update_exercise(ctx: Ctx, exercise_id: uuid.UUID, changes: dict) -> Exercise:
    exercise = _exercise(ctx, exercise_id)
    _check_exercise(changes)
    before = {k: getattr(exercise, k) for k in changes}
    for k, v in changes.items():
        setattr(exercise, k, v)
    _audit(ctx, "update", "exercise", exercise.id, logic.make_diff(before, changes))
    _commit(ctx)
    return exercise


def _test_count(ctx: Ctx, exercise_id: uuid.UUID) -> int:
    return ctx.db.scalar(select(func.count(TestCase.id)).where(TestCase.exercise_id == exercise_id)) or 0


def set_exercise_status(ctx: Ctx, exercise_id: uuid.UUID, publish: bool) -> dict:
    exercise = _exercise(ctx, exercise_id)
    if publish:
        blockers = logic.exercise_publish_blockers(exercise.title, exercise.prompt, exercise.language,
                                                   _test_count(ctx, exercise.id))
        if blockers:
            raise _refuse(" ".join(blockers), 409, "not_ready")
    old = exercise.status
    exercise.status = "published" if publish else "draft"
    _audit(ctx, "publish" if publish else "unpublish", "exercise", exercise.id,
           logic.make_diff({"status": old}, {"status": exercise.status}))
    _commit(ctx)
    return {"id": exercise.id, "status": exercise.status, "version": None}


def delete_exercise(ctx: Ctx, exercise_id: uuid.UUID) -> None:
    exercise = _exercise(ctx, exercise_id)
    if exercise.status == "published":
        raise _refuse("Unpublish the exercise before deleting it.")
    if ctx.db.scalar(select(func.count(CodeSubmission.id)).where(CodeSubmission.exercise_id == exercise.id)):
        raise _refuse("Students have submitted code for this exercise. Keep it as a draft instead of deleting it.")
    title = exercise.title
    ctx.db.delete(exercise)
    _audit(ctx, "delete", "exercise", exercise_id, {"title": [title, None]})
    _commit(ctx)


# ---- test cases (staff see everything, including hidden ones) ----


def list_test_cases(ctx: Ctx, exercise_id: uuid.UUID) -> list[TestCase]:
    exercise = _exercise(ctx, exercise_id)
    return list(ctx.db.scalars(select(TestCase).where(TestCase.exercise_id == exercise.id).order_by(TestCase.created_at, TestCase.id)))


def add_test_case(ctx: Ctx, exercise_id: uuid.UUID, data: dict) -> TestCase:
    exercise = _exercise(ctx, exercise_id)
    problems = logic.validate_test_case(data["input"], data["expected_output"], data["points"])
    if problems:
        raise _invalid(problems)
    case = TestCase(exercise_id=exercise.id, **data)
    ctx.db.add(case)
    ctx.db.flush()
    # Contents are not copied into the audit log: hidden tests are meant to stay hidden.
    _audit(ctx, "create", "test_case", case.id, {"exercise_id": [None, str(exercise.id)], "is_hidden": [None, case.is_hidden]})
    _commit(ctx)
    return case


def delete_test_case(ctx: Ctx, exercise_id: uuid.UUID, case_id: uuid.UUID) -> None:
    exercise = _exercise(ctx, exercise_id)
    case = _need(ctx.db.scalar(select(TestCase).where(TestCase.id == case_id, TestCase.exercise_id == exercise.id)))
    if exercise.status == "published" and _test_count(ctx, exercise.id) <= 1:
        raise _refuse("A published exercise needs at least one test case. Unpublish it first.")
    ctx.db.delete(case)
    _audit(ctx, "delete", "test_case", case_id, {"exercise_id": [str(exercise.id), None]})
    _commit(ctx)
