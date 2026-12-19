"""Project and certificate tests. Need PostgreSQL (see conftest.py)."""

import uuid

import pytest

pytest.importorskip("sqlalchemy")

from test_admin_api import build_course, make_user  # noqa: E402
from test_admin_assessment_api import new_quiz, single  # noqa: E402
from test_assistant_api import admin_client  # noqa: E402

A = "/api/v1/admin"
API = "/api/v1"


def make_project(admin, publish=True, **extra):
    body = {"slug": "p-" + uuid.uuid4().hex[:8], "title": "Todo app", "category": "python", "difficulty": "beginner",
            "requirements_md": "Build a todo app.", "criteria": ["Works", "Has tests"], **extra}
    project = admin.post(f"{A}/projects", json=body).json()
    if publish:
        assert admin.post(f"{A}/projects/{project['id']}/publish").status_code == 200
    return project


# ---- projects ----


def test_project_endpoints_need_login_and_admin(client, student_client):
    assert client.get(f"{API}/projects").status_code == 401
    assert student_client.get(f"{A}/projects").status_code == 403
    assert student_client.post(f"{A}/projects", json={}).status_code == 403
    assert student_client.get(f"{A}/project-submissions").status_code == 403


def test_drafts_are_hidden_and_incomplete_projects_cannot_publish(client_factory, db, student_client):
    admin = admin_client(client_factory, db)
    draft = make_project(admin, publish=False)
    assert draft["slug"] not in student_client.get(f"{API}/projects").text
    assert student_client.get(f"{API}/projects/{draft['slug']}").status_code == 404
    empty = make_project(admin, publish=False, requirements_md="")
    assert admin.post(f"{A}/projects/{empty['id']}/publish").status_code == 409


def test_category_filter_and_detail(client_factory, db, student_client):
    admin = admin_client(client_factory, db)
    py = make_project(admin)
    cpp = make_project(admin, category="cpp")
    listed = [p["slug"] for p in student_client.get(f"{API}/projects", params={"category": "cpp"}).json()]
    assert cpp["slug"] in listed and py["slug"] not in listed
    detail = student_client.get(f"{API}/projects/{py['slug']}").json()
    assert detail["criteria"] == ["Works", "Has tests"] and detail["can_submit"] is True


def test_bad_project_fields_are_rejected(client_factory, db):
    admin = admin_client(client_factory, db)
    base = {"slug": "ok-slug", "title": "T", "category": "python", "difficulty": "beginner"}
    assert admin.post(f"{A}/projects", json={**base, "slug": "Bad Slug"}).status_code == 422
    assert admin.post(f"{A}/projects", json={**base, "category": "ruby"}).status_code == 422
    assert admin.post(f"{A}/projects", json={**base, "criteria": [" "]}).status_code == 422


# ---- submissions and review ----


@pytest.mark.parametrize("url", ["http://github.com/x", "javascript:alert(1)", "https://localhost/x",
                                 "https://user:pw@github.com/x", "github.com/x", ""])
def test_unsafe_links_are_refused(client_factory, db, student_client, url):
    project = make_project(admin_client(client_factory, db))
    assert student_client.post(f"{API}/projects/{project['id']}/submissions", json={"url": url}).status_code == 422


def test_draft_project_cannot_be_submitted(client_factory, db, student_client):
    draft = make_project(admin_client(client_factory, db), publish=False)
    assert student_client.post(f"{API}/projects/{draft['id']}/submissions", json={"url": "https://github.com/a/b"}).status_code == 404


def test_full_review_cycle(client_factory, db, student_client):
    admin = admin_client(client_factory, db)
    project = make_project(admin)
    url = f"{API}/projects/{project['id']}/submissions"
    first = student_client.post(url, json={"url": "https://github.com/me/todo"})
    assert first.status_code == 201 and first.json()["status"] == "submitted"
    again = student_client.post(url, json={"url": "https://github.com/me/todo2"})
    assert again.status_code == 409 and again.json()["error"]["code"] == "cannot_submit"

    waiting = admin.get(f"{A}/project-submissions", params={"status": "submitted"}).json()
    mine = next(s for s in waiting if s["id"] == first.json()["id"])
    assert mine["student_name"] and "@" not in str(mine)

    assert admin.post(f"{A}/project-submissions/{mine['id']}/review", json={"outcome": "changes_requested"}).status_code == 422
    done = admin.post(f"{A}/project-submissions/{mine['id']}/review",
                      json={"outcome": "changes_requested", "feedback": "Add tests"})
    assert done.status_code == 200 and done.json()["status"] == "changes_requested"
    assert admin.post(f"{A}/project-submissions/{mine['id']}/review", json={"outcome": "approved"}).status_code == 409

    second = student_client.post(url, json={"url": "https://github.com/me/todo2"}).json()
    assert student_client.get(f"{API}/me/project-submissions").json()[0]["id"] == second["id"]
    admin.post(f"{A}/project-submissions/{second['id']}/review", json={"outcome": "approved"})
    detail = student_client.get(f"{API}/projects/{project['slug']}").json()
    assert detail["can_submit"] is False and [s["status"] for s in detail["my_submissions"]] == ["changes_requested", "approved"]
    assert student_client.post(url, json={"url": "https://github.com/me/todo3"}).status_code == 409


def test_admin_cannot_review_their_own_submission(client_factory, db):
    admin = admin_client(client_factory, db)
    project = make_project(admin)
    sub = admin.post(f"{API}/projects/{project['id']}/submissions", json={"url": "https://github.com/a/b"}).json()
    res = admin.post(f"{A}/project-submissions/{sub['id']}/review", json={"outcome": "approved"})
    assert res.status_code == 422


def test_students_do_not_see_each_others_submissions(client_factory, db, student_client):
    admin = admin_client(client_factory, db)
    project = make_project(admin)
    student_client.post(f"{API}/projects/{project['id']}/submissions", json={"url": "https://github.com/a/b"})
    other = make_user(db, "student", client_factory)
    assert other.get(f"{API}/me/project-submissions").json() == []
    assert other.get(f"{API}/projects/{project['slug']}").json()["my_submissions"] == []


def test_project_with_submissions_cannot_be_deleted(client_factory, db, student_client):
    admin = admin_client(client_factory, db)
    project = make_project(admin)
    student_client.post(f"{API}/projects/{project['id']}/submissions", json={"url": "https://github.com/a/b"})
    assert admin.delete(f"{A}/projects/{project['id']}").status_code == 409
    admin.post(f"{A}/projects/{project['id']}/unpublish")
    assert admin.delete(f"{A}/projects/{project['id']}").status_code == 409


# ---- certificates ----


def finishable_course(admin, with_quiz=True):
    """A published course with 2 lessons and (optionally) one published quiz. Returns course, lessons, quiz, question."""
    course, _, _, lessons = build_course(admin, lessons=2, publish_lessons=True)
    quiz = question = None
    if with_quiz:
        quiz = new_quiz(admin, course)
        question = admin.post(f"{A}/quizzes/{quiz['id']}/questions", json=single()).json()
        assert admin.post(f"{A}/quizzes/{quiz['id']}/publish").status_code == 200
    assert admin.post(f"{A}/courses/{course['id']}/publish").status_code == 200
    return course, lessons, quiz, question


def pass_quiz(student, quiz, question, correct=True):
    attempt = student.post(f"{API}/quizzes/{quiz['id']}/attempts").json()
    options = question["options"]
    pick = next(o["id"] for o in options if o["is_correct"] == correct)
    student.post(f"{API}/attempts/{attempt['attempt_id']}/submit", json={"answers": {question["id"]: pick}})


def complete(student, lessons):
    for lesson in lessons:
        assert student.post(f"{API}/lessons/{lesson['id']}/complete").status_code == 200


def test_certificate_needs_lessons_and_quizzes_done(client_factory, db, student_client):
    admin = admin_client(client_factory, db)
    course, lessons, quiz, question = finishable_course(admin)
    cid = course["id"]
    assert student_client.post(f"{API}/courses/{cid}/certificate").status_code == 409  # not enrolled
    student_client.post(f"{API}/courses/{cid}/enroll")

    state = student_client.get(f"{API}/courses/{cid}/certificate/eligibility").json()
    assert state["eligible"] is False and state["completed_lessons"] == 0 and state["quizzes_total"] == 1

    complete(student_client, lessons)
    pass_quiz(student_client, quiz, question, correct=False)  # failed attempt does not count
    assert student_client.post(f"{API}/courses/{cid}/certificate").status_code == 409
    pass_quiz(student_client, quiz, question)
    state = student_client.get(f"{API}/courses/{cid}/certificate/eligibility").json()
    assert state["eligible"] is True and state["quizzes_passed"] == 1


def test_certificate_is_issued_once_and_verifiable_publicly(client_factory, db, student_client, client):
    admin = admin_client(client_factory, db)
    course, lessons, quiz, question = finishable_course(admin)
    cid = course["id"]
    student_client.post(f"{API}/courses/{cid}/enroll")
    complete(student_client, lessons)
    pass_quiz(student_client, quiz, question)

    first = student_client.post(f"{API}/courses/{cid}/certificate")
    again = student_client.post(f"{API}/courses/{cid}/certificate")
    assert first.status_code == 201 and again.status_code == 200
    assert first.json()["code"] == again.json()["code"]
    assert [c["code"] for c in student_client.get(f"{API}/me/certificates").json()] == [first.json()["code"]]

    code = first.json()["code"]
    for spelling in (code, code.lower(), code.replace("-", " ")):
        res = client.get(f"{API}/certificates/verify/{spelling}")  # no login needed
        assert res.status_code == 200 and res.json()["valid"] is True
    body = client.get(f"{API}/certificates/verify/{code}").json()
    assert body["course_title"] == course["title"] and "@" not in str(body) and "email" not in str(body)


def test_unknown_and_malformed_codes_are_plain_404s(client):
    for code in ("CO-AAAA-AAAA-AAAA-AAAA", "nonsense", "CO-1234", "%27%20OR%201%3D1"):
        assert client.get(f"{API}/certificates/verify/{code}").status_code == 404
    assert client.get(f"{API}/certificates/verify/" + "A" * 100).status_code == 422


def test_course_without_a_quiz_needs_only_lessons(client_factory, db, student_client):
    admin = admin_client(client_factory, db)
    course, lessons, _, _ = finishable_course(admin, with_quiz=False)
    student_client.post(f"{API}/courses/{course['id']}/enroll")
    complete(student_client, lessons)
    assert student_client.post(f"{API}/courses/{course['id']}/certificate").status_code == 201


def test_revoked_certificate_fails_verification_and_cannot_be_reissued(client_factory, db, student_client, client):
    admin = admin_client(client_factory, db)
    course, lessons, _, _ = finishable_course(admin, with_quiz=False)
    cid = course["id"]
    student_client.post(f"{API}/courses/{cid}/enroll")
    complete(student_client, lessons)
    cert = student_client.post(f"{API}/courses/{cid}/certificate").json()

    revoked = admin.post(f"{A}/certificates/{cert['id']}/revoke", json={"reason": "Cheating"})
    assert revoked.status_code == 200 and revoked.json()["revoked"] is True
    assert client.get(f"{API}/certificates/verify/{cert['code']}").json()["valid"] is False
    assert student_client.post(f"{API}/courses/{cid}/certificate").status_code == 409
    assert admin.post(f"{A}/certificates/{cert['id']}/revoke", json={}).status_code == 409
    assert student_client.post(f"{A}/certificates/{cert['id']}/revoke", json={}).status_code == 403
    logs = admin.get(f"{A}/audit-logs", params={"entity_type": "certificate"}).json()["items"]
    assert any(l["action"] == "revoke" and l["entity_id"] == cert["id"] for l in logs)


def test_draft_course_gives_no_certificate_information(client_factory, db, student_client):
    admin = admin_client(client_factory, db)
    course, *_ = build_course(admin)  # draft
    assert student_client.get(f"{API}/courses/{course['id']}/certificate/eligibility").status_code == 404
    assert student_client.post(f"{API}/courses/{course['id']}/certificate").status_code == 404
