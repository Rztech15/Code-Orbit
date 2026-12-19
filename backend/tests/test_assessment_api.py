"""Quiz attempt tests. Need PostgreSQL (see conftest.py)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("sqlalchemy")

from test_learning_api import make_course  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.models.assessment import AnswerOption, Question, Quiz, QuizAttempt  # noqa: E402
from app.models.identity import Profile  # noqa: E402
from app.services.auth import get_or_create_role  # noqa: E402


def make_quiz(db, course, **overrides):
    """4 questions worth 1+2+1+1 = 5 points. Returns (quiz, ids) where ids maps names to ids."""
    quiz = Quiz(course_id=course.id, title="Module quiz", status="published", pass_score=60, **overrides)
    db.add(quiz)
    db.flush()

    def question(qtype, prompt, points, order, options=(), accepted=None):
        q = Question(
            quiz_id=quiz.id, type=qtype, prompt=prompt, points=points, sort_order=order,
            explanation=f"Because {prompt}", accepted_answers=accepted,
        )
        db.add(q)
        db.flush()
        made = []
        for i, (text, right) in enumerate(options):
            o = AnswerOption(question_id=q.id, text=text, is_correct=right, sort_order=i)
            db.add(o)
            made.append(o)
        db.flush()
        return q, made

    q1, o1 = question("single", "3 + 2?", 1, 1, [("4", False), ("5", True), ("6", False)])
    q2, o2 = question("multiple", "Pick the loops", 2, 2, [("for", True), ("if", False), ("while", True)])
    q3, _ = question("fill_blank", "Function that prints", 1, 3, accepted={"answers": ["print"]})
    q4, o4 = question("true_false", "Python is compiled only", 1, 4, [("True", False), ("False", True)])
    db.commit()
    ids = {
        "q1": q1.id, "q1_right": o1[1].id, "q1_wrong": o1[0].id,
        "q2": q2.id, "q2_right": [o2[0].id, o2[2].id], "q2_wrong": [o2[1].id],
        "q3": q3.id, "q4": q4.id, "q4_right": o4[1].id,
    }
    return quiz, ids


def perfect(ids):
    return {
        str(ids["q1"]): [str(ids["q1_right"])],
        str(ids["q2"]): [str(i) for i in ids["q2_right"]],
        str(ids["q3"]): "print",
        str(ids["q4"]): [str(ids["q4_right"])],
    }


def enrolled(student_client, db, **quiz_kwargs):
    course, _, _ = make_course(db)
    quiz, ids = make_quiz(db, course, **quiz_kwargs)
    assert student_client.post(f"/api/v1/courses/{course.id}/enroll").status_code == 201
    return course, quiz, ids


def start(client, quiz):
    res = client.post(f"/api/v1/quizzes/{quiz.id}/attempts")
    return res


def other_student(client_factory, db):
    user = Profile(
        email=f"o-{uuid.uuid4().hex[:6]}@example.com", password_hash=hash_password("a-good-password"),
        display_name="Other", email_verified_at=datetime.now(UTC),
    )
    user.roles = [get_or_create_role(db, "student")]
    db.add(user)
    db.commit()
    c = client_factory()
    assert c.post("/api/v1/auth/login", json={"email": user.email, "password": "a-good-password"}).status_code == 200
    return c


def test_quiz_requires_login_and_enrollment(client, student_client, db):
    course, _, _ = make_course(db)
    quiz, _ = make_quiz(db, course)
    assert client.post(f"/api/v1/quizzes/{quiz.id}/attempts").status_code == 401
    res = start(student_client, quiz)
    assert res.status_code == 403 and res.json()["error"]["code"] == "not_enrolled"


def test_draft_quiz_is_not_found(student_client, db):
    course, quiz, _ = enrolled(student_client, db)
    quiz.status = "draft"
    db.commit()
    assert start(student_client, quiz).status_code == 404
    assert student_client.get(f"/api/v1/quizzes/{quiz.id}").status_code == 404


def test_started_attempt_never_leaks_answers_or_explanations(student_client, db):
    _, quiz, _ = enrolled(student_client, db)
    res = start(student_client, quiz)
    assert res.status_code == 201
    text = res.text.lower()
    for forbidden in ("is_correct", "explanation", "because", "accepted", "iscorrect"):
        assert forbidden not in text
    questions = res.json()["questions"]
    assert len(questions) == 4
    assert next(q for q in questions if q["type"] == "fill_blank")["options"] == []


def test_perfect_attempt_scores_passes_and_explains(student_client, db):
    _, quiz, ids = enrolled(student_client, db)
    attempt = start(student_client, quiz).json()
    res = student_client.post(f"/api/v1/attempts/{attempt['attempt_id']}/submit", json={"answers": perfect(ids)})
    assert res.status_code == 200
    body = res.json()
    assert (body["score"], body["max_score"], body["percent"], body["passed"]) == (5, 5, 100, True)
    assert all(q["correct"] and q["explanation"].startswith("Because") for q in body["questions"])
    assert body["questions"][0]["correct_option_ids"] == [str(ids["q1_right"])]


def test_wrong_answers_fail_and_partial_multiple_select_gets_no_credit(student_client, db):
    _, quiz, ids = enrolled(student_client, db)
    attempt = start(student_client, quiz).json()
    answers = perfect(ids)
    answers[str(ids["q2"])] = [str(ids["q2_right"][0])]  # only one of two correct options
    answers[str(ids["q3"])] = "echo"
    body = student_client.post(f"/api/v1/attempts/{attempt['attempt_id']}/submit", json={"answers": answers}).json()
    assert body["score"] == 2  # q1 + q4 only
    assert body["percent"] == 40 and body["passed"] is False  # pass mark is 60
    by_id = {q["question_id"]: q for q in body["questions"]}
    assert by_id[str(ids["q2"])]["correct"] is False and by_id[str(ids["q2"])]["points_earned"] == 0


def test_show_answers_false_hides_correct_options_but_keeps_explanations(student_client, db):
    _, quiz, ids = enrolled(student_client, db, show_answers=False)
    attempt = start(student_client, quiz).json()
    body = student_client.post(
        f"/api/v1/attempts/{attempt['attempt_id']}/submit", json={"answers": {}}
    ).json()
    assert all(q["correct_option_ids"] is None and q["accepted_answers"] is None for q in body["questions"])
    assert all(q["explanation"] for q in body["questions"])


def test_empty_submission_scores_zero(student_client, db):
    _, quiz, _ = enrolled(student_client, db)
    attempt = start(student_client, quiz).json()
    body = student_client.post(f"/api/v1/attempts/{attempt['attempt_id']}/submit", json={"answers": {}}).json()
    assert body["score"] == 0 and body["passed"] is False


def test_garbage_answers_do_not_crash_or_score(student_client, db):
    _, quiz, ids = enrolled(student_client, db)
    attempt = start(student_client, quiz).json()
    answers = {str(ids["q1"]): [str(uuid.uuid4())], "not-a-question": ["x"], str(ids["q3"]): "<script>"}
    res = student_client.post(f"/api/v1/attempts/{attempt['attempt_id']}/submit", json={"answers": answers})
    assert res.status_code == 200 and res.json()["score"] == 0

    second = start(student_client, quiz).json()
    bad_shape = student_client.post(f"/api/v1/attempts/{second['attempt_id']}/submit", json={"answers": {"x": 5}})
    assert bad_shape.status_code == 422  # wrong answer type is a validation error, not a crash


def test_submit_twice_is_rejected(student_client, db):
    _, quiz, ids = enrolled(student_client, db)
    attempt = start(student_client, quiz).json()
    url = f"/api/v1/attempts/{attempt['attempt_id']}/submit"
    assert student_client.post(url, json={"answers": perfect(ids)}).status_code == 200
    again = student_client.post(url, json={"answers": perfect(ids)})
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_submitted"


def test_starting_again_resumes_open_attempt_without_using_an_attempt(student_client, db):
    _, quiz, _ = enrolled(student_client, db, max_attempts=1)
    first = start(student_client, quiz).json()
    second = start(student_client, quiz).json()
    assert first["attempt_id"] == second["attempt_id"]
    assert student_client.get(f"/api/v1/quizzes/{quiz.id}").json()["attempts_used"] == 0


def test_attempt_limit_is_enforced(student_client, db):
    _, quiz, ids = enrolled(student_client, db, max_attempts=2)
    for _ in range(2):
        attempt = start(student_client, quiz).json()
        student_client.post(f"/api/v1/attempts/{attempt['attempt_id']}/submit", json={"answers": perfect(ids)})
    res = start(student_client, quiz)
    assert res.status_code == 403 and res.json()["error"]["code"] == "attempt_limit_reached"
    info = student_client.get(f"/api/v1/quizzes/{quiz.id}").json()
    assert info["attempts_used"] == 2 and info["attempts_left"] == 0 and info["best_percent"] == 100


def test_unlimited_attempts_when_max_is_null(student_client, db):
    _, quiz, ids = enrolled(student_client, db)
    for _ in range(4):
        attempt = start(student_client, quiz).json()
        assert student_client.post(
            f"/api/v1/attempts/{attempt['attempt_id']}/submit", json={"answers": {}}
        ).status_code == 200
    assert student_client.get(f"/api/v1/quizzes/{quiz.id}").json()["attempts_left"] is None


def test_timed_quiz_late_submission_is_rejected_and_uses_the_attempt(student_client, db):
    _, quiz, ids = enrolled(student_client, db, time_limit_seconds=60, max_attempts=2)
    attempt = start(student_client, quiz).json()
    assert attempt["deadline"] is not None
    row = db.get(QuizAttempt, uuid.UUID(attempt["attempt_id"]))
    row.started_at = datetime.now(UTC) - timedelta(seconds=60 + 60)
    db.commit()

    res = student_client.post(f"/api/v1/attempts/{attempt['attempt_id']}/submit", json={"answers": perfect(ids)})
    assert res.status_code == 409 and res.json()["error"]["code"] == "attempt_expired"
    info = student_client.get(f"/api/v1/quizzes/{quiz.id}").json()
    assert info["attempts_used"] == 1 and info["attempts_left"] == 1
    history = student_client.get("/api/v1/me/quiz-history").json()
    assert history[0]["score"] == 0 and history[0]["passed"] is False


def test_timed_quiz_submission_within_grace_is_accepted(student_client, db):
    _, quiz, ids = enrolled(student_client, db, time_limit_seconds=60)
    attempt = start(student_client, quiz).json()
    row = db.get(QuizAttempt, uuid.UUID(attempt["attempt_id"]))
    row.started_at = datetime.now(UTC) - timedelta(seconds=65)  # 5s late, grace is 10s
    db.commit()
    res = student_client.post(f"/api/v1/attempts/{attempt['attempt_id']}/submit", json={"answers": perfect(ids)})
    assert res.status_code == 200 and res.json()["passed"] is True


def test_expired_open_attempt_is_closed_when_starting_again(student_client, db):
    _, quiz, _ = enrolled(student_client, db, time_limit_seconds=60, max_attempts=2)
    old = start(student_client, quiz).json()
    row = db.get(QuizAttempt, uuid.UUID(old["attempt_id"]))
    row.started_at = datetime.now(UTC) - timedelta(hours=1)
    db.commit()
    fresh = start(student_client, quiz).json()
    assert fresh["attempt_id"] != old["attempt_id"]
    assert student_client.get(f"/api/v1/quizzes/{quiz.id}").json()["attempts_used"] == 1


def test_other_students_cannot_read_or_submit_my_attempt(student_client, client_factory, db):
    _, quiz, ids = enrolled(student_client, db)
    attempt = start(student_client, quiz).json()
    other = other_student(client_factory, db)
    url = f"/api/v1/attempts/{attempt['attempt_id']}"
    assert other.post(f"{url}/submit", json={"answers": perfect(ids)}).status_code == 404
    assert other.get(url).status_code == 404
    student_client.post(f"{url}/submit", json={"answers": perfect(ids)})
    assert other.get(url).status_code == 404


def test_in_progress_attempt_has_no_result_yet(student_client, db):
    _, quiz, _ = enrolled(student_client, db)
    attempt = start(student_client, quiz).json()
    res = student_client.get(f"/api/v1/attempts/{attempt['attempt_id']}")
    assert res.status_code == 409 and res.json()["error"]["code"] == "attempt_in_progress"


def test_history_and_dashboard_summary_reflect_real_attempts(student_client, db):
    _, quiz, ids = enrolled(student_client, db)
    a1 = start(student_client, quiz).json()
    student_client.post(f"/api/v1/attempts/{a1['attempt_id']}/submit", json={"answers": {}})  # 0%
    a2 = start(student_client, quiz).json()
    student_client.post(f"/api/v1/attempts/{a2['attempt_id']}/submit", json={"answers": perfect(ids)})  # 100%

    history = student_client.get("/api/v1/me/quiz-history").json()
    assert [h["percent"] for h in history] == [100, 0]  # newest first
    summary = student_client.get("/api/v1/me/dashboard").json()["quiz_summary"]
    assert summary == {"attempts": 2, "passed": 1, "average_percent": 50}
    review = student_client.get(f"/api/v1/attempts/{a2['attempt_id']}")
    assert review.status_code == 200 and review.json()["score"] == 5
