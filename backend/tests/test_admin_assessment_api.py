"""Quiz and exercise authoring tests. Need PostgreSQL (see conftest.py)."""

import uuid

import pytest

pytest.importorskip("sqlalchemy")

from test_admin_api import build_course, make_user  # noqa: E402
from test_assistant_api import admin_client  # noqa: E402

A = "/api/v1/admin"


def single(prompt="2+2?", right="4"):
    return {"type": "single", "prompt": prompt, "points": 1, "explanation": f"Because {prompt}",
            "options": [{"text": "3", "is_correct": False}, {"text": right, "is_correct": right == "4"},
                        {"text": "5", "is_correct": False}]}


def new_quiz(admin, course, **extra):
    res = admin.post(f"{A}/courses/{course['id']}/quizzes", json={"title": "Check", "pass_score": 50, **extra})
    assert res.status_code == 201
    return res.json()


def published_course(admin):
    course, _, _, lessons = build_course(admin, publish_lessons=True)
    assert admin.post(f"{A}/courses/{course['id']}/publish").status_code == 200
    return course, lessons


# ---- quizzes ----


def test_authoring_is_staff_only(client, student_client):
    cid = uuid.uuid4()
    assert client.post(f"{A}/courses/{cid}/quizzes", json={"title": "x"}).status_code == 401
    assert student_client.post(f"{A}/courses/{cid}/quizzes", json={"title": "x"}).status_code == 403
    assert student_client.get(f"{A}/exercises/{cid}/test-cases").status_code == 403


def test_instructor_authors_only_in_assigned_courses(client_factory, db):
    admin = admin_client(client_factory, db)
    teacher = make_user(db, "instructor", client_factory)
    mine, *_ = build_course(admin)
    other, *_ = build_course(admin)
    admin.post(f"{A}/courses/{mine['id']}/instructors", json={"user_id": str(teacher.user_id)})
    assert teacher.post(f"{A}/courses/{mine['id']}/quizzes", json={"title": "Mine"}).status_code == 201
    assert teacher.post(f"{A}/courses/{other['id']}/quizzes", json={"title": "Not mine"}).status_code == 404
    foreign = new_quiz(admin, other)
    assert teacher.get(f"{A}/quizzes/{foreign['id']}").status_code == 404


def test_invalid_questions_are_refused_with_a_reason(client_factory, db):
    admin = admin_client(client_factory, db)
    course, *_ = build_course(admin)
    quiz = new_quiz(admin, course)
    no_correct = {**single(), "options": [{"text": "a", "is_correct": False}, {"text": "b", "is_correct": False}]}
    res = admin.post(f"{A}/quizzes/{quiz['id']}/questions", json=no_correct)
    assert res.status_code == 422 and "correct" in res.json()["error"]["message"]
    fill_with_options = {"type": "fill_blank", "prompt": "p", "accepted_answers": {"answers": ["x"]},
                         "options": [{"text": "a", "is_correct": True}]}
    assert admin.post(f"{A}/quizzes/{quiz['id']}/questions", json=fill_with_options).status_code == 422
    assert admin.post(f"{A}/quizzes/{quiz['id']}/questions", json={**single(), "type": "essay"}).status_code == 422


def test_quiz_cannot_publish_empty_and_publishes_when_valid(client_factory, db):
    admin = admin_client(client_factory, db)
    course, *_ = build_course(admin)
    quiz = new_quiz(admin, course)
    assert admin.post(f"{A}/quizzes/{quiz['id']}/publish").status_code == 409
    admin.post(f"{A}/quizzes/{quiz['id']}/questions", json=single())
    assert admin.post(f"{A}/quizzes/{quiz['id']}/publish").json()["status"] == "published"


def test_quiz_lesson_must_belong_to_the_same_course(client_factory, db):
    admin = admin_client(client_factory, db)
    course, *_ = build_course(admin)
    _, _, _, other_lessons = build_course(admin)
    res = admin.post(f"{A}/courses/{course['id']}/quizzes", json={"title": "x", "lesson_id": other_lessons[0]["id"]})
    assert res.status_code == 400


def test_author_a_quiz_and_a_student_takes_it(client_factory, db, student_client):
    admin = admin_client(client_factory, db)
    course, _ = published_course(admin)
    quiz = new_quiz(admin, course)
    q1 = admin.post(f"{A}/quizzes/{quiz['id']}/questions", json=single()).json()
    q2 = admin.post(f"{A}/quizzes/{quiz['id']}/questions", json={
        "type": "fill_blank", "prompt": "Print function", "points": 2, "accepted_answers": {"answers": ["print"]}}).json()
    admin.post(f"{A}/quizzes/{quiz['id']}/publish")
    student_client.post(f"/api/v1/courses/{course['id']}/enroll")

    attempt = student_client.post(f"/api/v1/quizzes/{quiz['id']}/attempts").json()
    right = next(o["id"] for o in q1["options"] if o["is_correct"])
    res = student_client.post(f"/api/v1/attempts/{attempt['attempt_id']}/submit",
                              json={"answers": {q1["id"]: right, q2["id"]: " PRINT "}}).json()
    assert (res["score"], res["max_score"], res["passed"]) == (3, 3, True)


def test_reorder_questions(client_factory, db):
    admin = admin_client(client_factory, db)
    course, *_ = build_course(admin)
    quiz = new_quiz(admin, course)
    ids = [admin.post(f"{A}/quizzes/{quiz['id']}/questions", json=single(f"Q{n}")).json()["id"] for n in range(3)]
    assert admin.post(f"{A}/quizzes/{quiz['id']}/questions/reorder", json={"ids": ids[::-1]}).status_code == 204
    assert [q["id"] for q in admin.get(f"{A}/quizzes/{quiz['id']}").json()["questions"]] == ids[::-1]
    assert admin.post(f"{A}/quizzes/{quiz['id']}/questions/reorder", json={"ids": ids[:1]}).status_code == 400


def test_changing_a_question_type_needs_matching_options(client_factory, db):
    admin = admin_client(client_factory, db)
    course, *_ = build_course(admin)
    quiz = new_quiz(admin, course)
    q = admin.post(f"{A}/quizzes/{quiz['id']}/questions", json=single()).json()
    res = admin.patch(f"{A}/questions/{q['id']}", json={"type": "fill_blank", "accepted_answers": {"answers": ["4"]}})
    assert res.status_code == 200 and res.json()["options"] == []
    assert admin.patch(f"{A}/questions/{q['id']}", json={"type": "single"}).status_code == 422


# ---- grading is locked once students have attempts ----


def quiz_with_attempt(admin, student, db):
    course, _ = published_course(admin)
    quiz = new_quiz(admin, course)
    q = admin.post(f"{A}/quizzes/{quiz['id']}/questions", json=single()).json()
    admin.post(f"{A}/quizzes/{quiz['id']}/publish")
    student.post(f"/api/v1/courses/{course['id']}/enroll")
    attempt = student.post(f"/api/v1/quizzes/{quiz['id']}/attempts").json()
    right = next(o["id"] for o in q["options"] if o["is_correct"])
    student.post(f"/api/v1/attempts/{attempt['attempt_id']}/submit", json={"answers": {q["id"]: right}})
    return quiz, q


def test_grading_cannot_change_after_students_have_attempted(client_factory, db, student_client):
    admin = admin_client(client_factory, db)
    quiz, q = quiz_with_attempt(admin, student_client, db)

    flipped = [{"text": o["text"], "is_correct": not o["is_correct"]} for o in q["options"]]
    res = admin.patch(f"{A}/questions/{q['id']}", json={"options": flipped})
    assert res.status_code == 409 and res.json()["error"]["code"] == "quiz_locked"
    assert admin.patch(f"{A}/questions/{q['id']}", json={"points": 5}).status_code == 409
    assert admin.delete(f"{A}/questions/{q['id']}").status_code == 409
    assert admin.post(f"{A}/quizzes/{quiz['id']}/questions", json=single("New")).status_code == 409

    # Fixing the wording is allowed, and the option ids stay the same so past attempts still match.
    fixed = admin.patch(f"{A}/questions/{q['id']}", json={"prompt": "What is 2 + 2?"})
    assert fixed.status_code == 200
    assert [o["id"] for o in fixed.json()["options"]] == [o["id"] for o in q["options"]]


def test_quiz_with_attempts_cannot_be_deleted(client_factory, db, student_client):
    admin = admin_client(client_factory, db)
    quiz, _ = quiz_with_attempt(admin, student_client, db)
    assert admin.delete(f"{A}/quizzes/{quiz['id']}").status_code == 409  # still published
    admin.post(f"{A}/quizzes/{quiz['id']}/unpublish")
    assert admin.delete(f"{A}/quizzes/{quiz['id']}").status_code == 409  # has attempts


def test_staff_view_shows_answers_students_never_do(client_factory, db, student_client):
    admin = admin_client(client_factory, db)
    quiz, _ = quiz_with_attempt(admin, student_client, db)
    full = admin.get(f"{A}/quizzes/{quiz['id']}").json()
    assert full["has_attempts"] is True and any(o["is_correct"] for o in full["questions"][0]["options"])
    assert "is_correct" not in student_client.get(f"/api/v1/quizzes/{quiz['id']}").text


# ---- exercises and test cases ----


def new_exercise(admin, lesson, **extra):
    res = admin.post(f"{A}/lessons/{lesson['id']}/exercises", json={
        "title": "Sum", "prompt": "Add two numbers", "language": "python", "hints": ["Use int()", "Use +"], **extra})
    assert res.status_code == 201
    return res.json()


def test_exercise_validation(client_factory, db):
    admin = admin_client(client_factory, db)
    _, _, _, lessons = build_course(admin)
    base = {"title": "x", "prompt": "p", "language": "python"}
    url = f"{A}/lessons/{lessons[0]['id']}/exercises"
    assert admin.post(url, json={**base, "language": "html"}).status_code == 422  # not grading-capable
    assert admin.post(url, json={**base, "language": "cobol"}).status_code == 422
    assert admin.post(url, json={**base, "hints": [" "]}).status_code == 422
    assert admin.post(url, json={**base, "hints": ["x"] * 11}).status_code == 422
    assert admin.post(url, json={**base, "time_limit_seconds": 60}).status_code == 422
    assert admin.post(url, json={**base, "memory_limit_mb": 99999}).status_code == 422


def test_exercise_needs_a_test_case_to_publish(client_factory, db):
    admin = admin_client(client_factory, db)
    _, _, _, lessons = build_course(admin)
    ex = new_exercise(admin, lessons[0])
    assert admin.post(f"{A}/exercises/{ex['id']}/publish").status_code == 409
    assert admin.post(f"{A}/exercises/{ex['id']}/test-cases", json={"input": "1 2", "expected_output": "3"}).status_code == 201
    assert admin.post(f"{A}/exercises/{ex['id']}/publish").json()["status"] == "published"


def test_test_case_validation_and_last_case_protection(client_factory, db):
    admin = admin_client(client_factory, db)
    _, _, _, lessons = build_course(admin)
    ex = new_exercise(admin, lessons[0])
    url = f"{A}/exercises/{ex['id']}/test-cases"
    assert admin.post(url, json={"expected_output": "   "}).status_code == 422
    case = admin.post(url, json={"input": "1 2", "expected_output": "3"}).json()
    admin.post(f"{A}/exercises/{ex['id']}/publish")
    assert admin.delete(f"{url}/{case['id']}").status_code == 409
    admin.post(f"{A}/exercises/{ex['id']}/unpublish")
    assert admin.delete(f"{url}/{case['id']}").status_code == 204


def test_hidden_test_cases_reach_staff_but_never_students(client_factory, db, student_client):
    admin = admin_client(client_factory, db)
    course, lessons = published_course(admin)
    ex = new_exercise(admin, lessons[0])
    secret = "HIDDEN-" + uuid.uuid4().hex
    admin.post(f"{A}/exercises/{ex['id']}/test-cases", json={"input": "1", "expected_output": "visible-out"})
    admin.post(f"{A}/exercises/{ex['id']}/test-cases", json={"input": "2", "expected_output": secret, "is_hidden": True})
    admin.post(f"{A}/exercises/{ex['id']}/publish")

    assert secret in admin.get(f"{A}/exercises/{ex['id']}/test-cases").text
    student_client.post(f"/api/v1/courses/{course['id']}/enroll")
    view = student_client.get(f"/api/v1/exercises/{ex['id']}")
    assert view.status_code == 200 and secret not in view.text
    logs = admin.get(f"{A}/audit-logs", params={"entity_type": "test_case"}).text
    assert secret not in logs  # hidden test contents are not copied into the audit log


def test_students_cannot_see_draft_exercises(client_factory, db, student_client):
    admin = admin_client(client_factory, db)
    course, lessons = published_course(admin)
    ex = new_exercise(admin, lessons[0])
    student_client.post(f"/api/v1/courses/{course['id']}/enroll")
    assert student_client.get(f"/api/v1/exercises/{ex['id']}").status_code == 404


def test_published_exercise_cannot_be_deleted(client_factory, db):
    admin = admin_client(client_factory, db)
    _, _, _, lessons = build_course(admin)
    ex = new_exercise(admin, lessons[0])
    admin.post(f"{A}/exercises/{ex['id']}/test-cases", json={"expected_output": "1"})
    admin.post(f"{A}/exercises/{ex['id']}/publish")
    assert admin.delete(f"{A}/exercises/{ex['id']}").status_code == 409
    admin.post(f"{A}/exercises/{ex['id']}/unpublish")
    assert admin.delete(f"{A}/exercises/{ex['id']}").status_code == 204


def test_instructor_exercise_scope(client_factory, db):
    admin = admin_client(client_factory, db)
    teacher = make_user(db, "instructor", client_factory)
    mine, _, _, my_lessons = build_course(admin)
    _, _, _, other_lessons = build_course(admin)
    admin.post(f"{A}/courses/{mine['id']}/instructors", json={"user_id": str(teacher.user_id)})
    assert teacher.post(f"{A}/lessons/{my_lessons[0]['id']}/exercises",
                        json={"title": "x", "prompt": "p", "language": "python"}).status_code == 201
    assert teacher.post(f"{A}/lessons/{other_lessons[0]['id']}/exercises",
                        json={"title": "x", "prompt": "p", "language": "python"}).status_code == 404
