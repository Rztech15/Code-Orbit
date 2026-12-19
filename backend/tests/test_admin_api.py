"""Admin tests. Need PostgreSQL (see conftest.py)."""

import uuid
from datetime import UTC, datetime

import pytest

pytest.importorskip("sqlalchemy")

from test_assistant_api import admin_client  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.models.identity import Profile  # noqa: E402
from app.services.auth import get_or_create_role  # noqa: E402


def make_user(db, role, client_factory):
    user = Profile(email=f"{role}-{uuid.uuid4().hex[:6]}@example.com", password_hash=hash_password("a-good-password"),
                   display_name=role.title(), email_verified_at=datetime.now(UTC))
    user.roles = [get_or_create_role(db, "student")] + ([get_or_create_role(db, role)] if role != "student" else [])
    db.add(user)
    db.commit()
    c = client_factory()
    assert c.post("/api/v1/auth/login", json={"email": user.email, "password": "a-good-password"}).status_code == 200
    c.user_id = user.id
    return c


def slug():
    return "c-" + uuid.uuid4().hex[:8]


def build_course(admin, lessons=1, publish_lessons=False):
    """Course > module > chapter > lessons, all drafts. Returns ids."""
    course = admin.post("/api/v1/admin/courses", json={"slug": slug(), "title": "Python", "description": "Learn it"}).json()
    module = admin.post(f"/api/v1/admin/courses/{course['id']}/modules", json={"title": "Basics"}).json()
    chapter = admin.post(f"/api/v1/admin/modules/{module['id']}/chapters", json={"title": "Start"}).json()
    made = [admin.post(f"/api/v1/admin/chapters/{chapter['id']}/lessons",
                       json={"title": f"Lesson {n}", "content_md": f"Body {n}"}).json() for n in range(lessons)]
    if publish_lessons:
        for item in (module, chapter):
            kind = "modules" if item is module else "chapters"
            assert admin.post(f"/api/v1/admin/{kind}/{item['id']}/publish").status_code == 200
        for lesson in made:
            assert admin.post(f"/api/v1/admin/lessons/{lesson['id']}/publish").status_code == 200
    return course, module, chapter, made


# ---- access control ----


ADMIN_ONLY = [("get", "/admin/users"), ("get", "/admin/audit-logs"), ("get", "/admin/reports/overview"),
              ("get", "/admin/learning-paths"), ("get", "/admin/knowledge/faq")]


@pytest.mark.parametrize("method,path", ADMIN_ONLY)
def test_admin_endpoints_reject_anonymous_and_students(client, student_client, method, path):
    assert getattr(client, method)(f"/api/v1{path}").status_code == 401
    assert getattr(student_client, method)(f"/api/v1{path}").status_code == 403


def test_instructor_cannot_use_admin_only_endpoints(client_factory, db):
    instructor = make_user(db, "instructor", client_factory)
    for _, path in ADMIN_ONLY:
        assert instructor.get(f"/api/v1{path}").status_code == 403
    assert instructor.post("/api/v1/admin/courses", json={"slug": slug(), "title": "X"}).status_code == 403


def test_instructor_only_reaches_assigned_courses(client_factory, db):
    admin = admin_client(client_factory, db)
    instructor = make_user(db, "instructor", client_factory)
    mine, module, _, lessons = build_course(admin)
    other, _, _, _ = build_course(admin)
    assert admin.post(f"/api/v1/admin/courses/{mine['id']}/instructors", json={"user_id": str(instructor.user_id)}).status_code == 204

    assert [c["id"] for c in instructor.get("/api/v1/admin/courses").json()] == [mine["id"]]
    assert instructor.get(f"/api/v1/admin/courses/{mine['id']}").status_code == 200
    assert instructor.get(f"/api/v1/admin/courses/{other['id']}").status_code == 404
    assert instructor.patch(f"/api/v1/admin/lessons/{lessons[0]['id']}", json={"title": "Edited"}).status_code == 200
    assert instructor.patch(f"/api/v1/admin/courses/{mine['id']}", json={"is_free": True}).status_code == 403


def test_only_instructors_can_be_assigned(client_factory, db):
    admin = admin_client(client_factory, db)
    student = make_user(db, "student", client_factory)
    course, *_ = build_course(admin)
    assert admin.post(f"/api/v1/admin/courses/{course['id']}/instructors", json={"user_id": str(student.user_id)}).status_code == 400


# ---- curriculum and publishing ----


def test_drafts_are_invisible_to_students_until_published(client_factory, db, student_client):
    admin = admin_client(client_factory, db)
    course, *_ = build_course(admin, publish_lessons=True)
    assert student_client.get(f"/api/v1/courses/{course['slug']}").status_code == 404

    res = admin.post(f"/api/v1/admin/courses/{course['id']}/publish")
    assert res.status_code == 200 and res.json()["version"] == 1
    assert student_client.get(f"/api/v1/courses/{course['slug']}").status_code == 200

    assert admin.post(f"/api/v1/admin/courses/{course['id']}/unpublish").status_code == 200
    assert student_client.get(f"/api/v1/courses/{course['slug']}").status_code == 404


def test_course_cannot_publish_without_a_published_lesson(client_factory, db):
    admin = admin_client(client_factory, db)
    course, *_ = build_course(admin)  # everything still draft
    res = admin.post(f"/api/v1/admin/courses/{course['id']}/publish")
    assert res.status_code == 409 and res.json()["error"]["code"] == "not_ready"


def test_empty_lesson_cannot_publish(client_factory, db):
    admin = admin_client(client_factory, db)
    _, _, chapter, _ = build_course(admin, lessons=0)
    lesson = admin.post(f"/api/v1/admin/chapters/{chapter['id']}/lessons", json={"title": "Blank"}).json()
    assert admin.post(f"/api/v1/admin/lessons/{lesson['id']}/publish").status_code == 409


def test_slug_rules_and_duplicates(client_factory, db):
    admin = admin_client(client_factory, db)
    assert admin.post("/api/v1/admin/courses", json={"slug": "Bad Slug", "title": "X"}).status_code == 422
    s = slug()
    assert admin.post("/api/v1/admin/courses", json={"slug": s, "title": "X"}).status_code == 201
    dup = admin.post("/api/v1/admin/courses", json={"slug": s, "title": "Y"})
    assert dup.status_code == 409


def test_lesson_slug_comes_from_title_and_unknown_fields_are_rejected(client_factory, db):
    admin = admin_client(client_factory, db)
    _, _, chapter, _ = build_course(admin, lessons=0)
    made = admin.post(f"/api/v1/admin/chapters/{chapter['id']}/lessons", json={"title": "For Loops"}).json()
    assert made["slug"] == "for-loops" and made["status"] == "draft"
    assert admin.patch(f"/api/v1/admin/lessons/{made['id']}", json={"status": "published"}).status_code == 422


def test_reorder_lessons(client_factory, db):
    admin = admin_client(client_factory, db)
    _, _, chapter, lessons = build_course(admin, lessons=3)
    ids = [l["id"] for l in lessons]
    assert admin.post(f"/api/v1/admin/chapters/{chapter['id']}/lessons/reorder", json={"ids": ids[::-1]}).status_code == 204
    got = [admin.get(f"/api/v1/admin/lessons/{i}").json()["sort_order"] for i in ids]
    assert got == [3, 2, 1]
    assert admin.post(f"/api/v1/admin/chapters/{chapter['id']}/lessons/reorder", json={"ids": ids[:2]}).status_code == 400
    assert admin.post(f"/api/v1/admin/chapters/{chapter['id']}/lessons/reorder", json={"ids": [ids[0]] * 3}).status_code == 400


def test_course_tree_lists_everything_in_order(client_factory, db):
    admin = admin_client(client_factory, db)
    course, _, _, lessons = build_course(admin, lessons=2)
    tree = admin.get(f"/api/v1/admin/courses/{course['id']}").json()
    assert [l["id"] for l in tree["modules"][0]["chapters"][0]["lessons"]] == [l["id"] for l in lessons]


def test_published_content_cannot_be_deleted(client_factory, db):
    admin = admin_client(client_factory, db)
    _, _, _, lessons = build_course(admin, publish_lessons=True)
    assert admin.delete(f"/api/v1/admin/lessons/{lessons[0]['id']}").status_code == 409
    admin.post(f"/api/v1/admin/lessons/{lessons[0]['id']}/unpublish")
    assert admin.delete(f"/api/v1/admin/lessons/{lessons[0]['id']}").status_code == 204


def test_course_with_enrolled_students_cannot_be_deleted(client_factory, db, student_client):
    admin = admin_client(client_factory, db)
    course, *_ = build_course(admin, publish_lessons=True)
    admin.post(f"/api/v1/admin/courses/{course['id']}/publish")
    student_client.post(f"/api/v1/courses/{course['id']}/enroll")
    admin.post(f"/api/v1/admin/courses/{course['id']}/unpublish")
    assert admin.delete(f"/api/v1/admin/courses/{course['id']}").status_code == 409
    assert admin.post(f"/api/v1/admin/courses/{course['id']}/archive").json()["status"] == "archived"


# ---- versions ----


def test_publishing_saves_versions_and_restore_brings_text_back(client_factory, db):
    admin = admin_client(client_factory, db)
    _, _, _, lessons = build_course(admin, publish_lessons=True)
    lid = lessons[0]["id"]
    admin.patch(f"/api/v1/admin/lessons/{lid}", json={"content_md": "Second text"})
    assert admin.post(f"/api/v1/admin/lessons/{lid}/publish").json()["version"] == 2
    assert [v["version"] for v in admin.get(f"/api/v1/admin/lessons/{lid}/versions").json()] == [2, 1]

    assert admin.post(f"/api/v1/admin/lessons/{lid}/restore/1").json()["content_md"] == "Body 0"
    assert admin.post(f"/api/v1/admin/lessons/{lid}/restore/99").status_code == 404


# ---- knowledge base feeds the assistant ----


def test_faq_must_be_published_to_answer_students(client_factory, db, student_client):
    admin = admin_client(client_factory, db)
    word = "zq" + uuid.uuid4().hex[:10]
    faq = admin.post("/api/v1/admin/knowledge/faq", json={"question": f"What is {word}?", "answer": "A verified answer."}).json()
    ask = lambda: student_client.post("/api/v1/assistant/ask", json={"question": word}).json()  # noqa: E731
    assert ask()["kind"] == "none"
    assert admin.post(f"/api/v1/admin/knowledge/faq/{faq['id']}/publish").status_code == 200
    assert ask()["reply"] == "A verified answer."
    admin.post(f"/api/v1/admin/knowledge/faq/{faq['id']}/unpublish")
    assert ask()["kind"] == "none"


# ---- users and roles ----


def test_admin_can_make_instructors_but_not_admins(client_factory, db):
    admin = admin_client(client_factory, db)
    student = make_user(db, "student", client_factory)
    ok = admin.patch(f"/api/v1/admin/users/{student.user_id}", json={"roles": ["student", "instructor"]})
    assert ok.status_code == 200 and ok.json()["roles"] == ["instructor", "student"]
    assert admin.patch(f"/api/v1/admin/users/{student.user_id}", json={"roles": ["student", "admin"]}).status_code == 403


def test_nobody_can_remove_their_own_admin_access_or_deactivate_themselves(client_factory, db):
    admin = admin_client(client_factory, db)
    me = admin.get("/api/v1/me").json()["id"]
    assert admin.patch(f"/api/v1/admin/users/{me}", json={"roles": ["student"]}).status_code == 403
    assert admin.patch(f"/api/v1/admin/users/{me}", json={"is_active": False}).status_code == 403


def test_deactivated_users_are_signed_out_everywhere(client_factory, db):
    admin = admin_client(client_factory, db)
    student = make_user(db, "student", client_factory)
    assert student.get("/api/v1/me").status_code == 200
    assert admin.patch(f"/api/v1/admin/users/{student.user_id}", json={"is_active": False}).status_code == 200
    assert student.get("/api/v1/me").status_code == 401


def test_user_list_searches_and_never_exposes_password_hashes(client_factory, db):
    admin = admin_client(client_factory, db)
    make_user(db, "student", client_factory)
    body = admin.get("/api/v1/admin/users", params={"q": "student-"}).json()
    assert body["total"] >= 1 and "hash" not in str(body).lower()
    assert admin.get("/api/v1/admin/users", params={"q": "%"}).status_code == 200


# ---- audit and reports ----


def test_every_write_is_audited_without_secrets(client_factory, db):
    admin = admin_client(client_factory, db)
    course, *_ = build_course(admin)
    admin.patch(f"/api/v1/admin/courses/{course['id']}", json={"title": "Renamed"})
    logs = admin.get("/api/v1/admin/audit-logs", params={"entity_type": "course"}).json()["items"]
    mine = [l for l in logs if l["entity_id"] == course["id"]]
    assert {"create", "update"} <= {l["action"] for l in mine}
    update = next(l for l in mine if l["action"] == "update")
    assert update["diff"]["title"] == ["Python", "Renamed"]
    assert "password" not in str(logs).lower()


def test_failed_publish_is_not_audited_as_a_publish(client_factory, db):
    admin = admin_client(client_factory, db)
    course, *_ = build_course(admin)
    admin.post(f"/api/v1/admin/courses/{course['id']}/publish")  # refused
    logs = admin.get("/api/v1/admin/audit-logs", params={"entity_type": "course"}).json()["items"]
    assert "publish" not in {l["action"] for l in logs if l["entity_id"] == course["id"]}


def test_overview_reports_real_counts(client_factory, db, student_client):
    admin = admin_client(client_factory, db)
    before = admin.get("/api/v1/admin/reports/overview").json()
    course, *_ = build_course(admin, publish_lessons=True)
    admin.post(f"/api/v1/admin/courses/{course['id']}/publish")
    student_client.post(f"/api/v1/courses/{course['id']}/enroll")
    after = admin.get("/api/v1/admin/reports/overview").json()
    assert after["published_courses"] == before["published_courses"] + 1
    assert after["published_lessons"] == before["published_lessons"] + 1
    assert after["enrollments"] == before["enrollments"] + 1
