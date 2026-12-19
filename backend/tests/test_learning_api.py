"""Learning flow tests. Need PostgreSQL (see conftest.py)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("sqlalchemy")

from app.models.learning import Chapter, Course, Lesson, Module  # noqa: E402
from app.models.platform import Plan, Subscription  # noqa: E402


def make_course(db, *, lessons=3, is_free=True, status="published", title=None):
    """One module, one chapter, N published lessons."""
    slug = f"course-{uuid.uuid4().hex[:8]}"
    course = Course(slug=slug, title=title or f"Course {slug}", level="beginner", is_free=is_free, status=status)
    db.add(course)
    db.flush()
    module = Module(course_id=course.id, title="M1", sort_order=1, status="published")
    db.add(module)
    db.flush()
    chapter = Chapter(module_id=module.id, title="C1", sort_order=1, status="published")
    db.add(chapter)
    db.flush()
    made = []
    for i in range(1, lessons + 1):
        lesson = Lesson(
            chapter_id=chapter.id, slug=f"l{i}", title=f"Lesson {i}", content_md=f"Body {i}", sort_order=i,
            status="published",
        )
        db.add(lesson)
        made.append(lesson)
    db.commit()
    return course, made, chapter


def test_catalog_hides_drafts_and_supports_search(client, db):
    visible, _, _ = make_course(db, title="Zebra Python Basics")
    hidden, _, _ = make_course(db, title="Zebra Secret Draft", status="draft")

    res = client.get("/api/v1/courses", params={"q": "zebra"})
    slugs = {c["slug"] for c in res.json()["items"]}
    assert visible.slug in slugs and hidden.slug not in slugs
    assert client.get(f"/api/v1/courses/{hidden.slug}").status_code == 404


def test_search_treats_percent_literally(client, db):
    make_course(db, title="Plain Course")
    res = client.get("/api/v1/courses", params={"q": "%"})
    assert res.status_code == 200 and res.json()["total"] == 0


def test_course_outline_has_no_lesson_content_and_skips_draft_lessons(client, db):
    course, lessons, _ = make_course(db, lessons=2)
    lessons[1].status = "draft"
    db.commit()
    body = client.get(f"/api/v1/courses/{course.slug}").json()
    titles = [l["title"] for m in body["modules"] for c in m["chapters"] for l in c["lessons"]]
    assert titles == ["Lesson 1"]
    assert "content_md" not in str(body)


def test_lesson_requires_login_and_enrollment(client, student_client, db):
    course, lessons, _ = make_course(db)
    url = f"/api/v1/lessons/{lessons[0].id}"
    assert client.get(url).status_code == 401
    assert student_client.get(url).status_code == 403
    assert student_client.post(f"/api/v1/courses/{course.id}/enroll").status_code == 201
    res = student_client.get(url)
    assert res.status_code == 200 and res.json()["content_md"] == "Body 1"


def test_lesson_navigation_links(student_client, db):
    course, lessons, _ = make_course(db, lessons=3)
    student_client.post(f"/api/v1/courses/{course.id}/enroll")
    mid = student_client.get(f"/api/v1/lessons/{lessons[1].id}").json()
    assert mid["previous_lesson_id"] == str(lessons[0].id)
    assert mid["next_lesson_id"] == str(lessons[2].id)


def test_complete_is_idempotent_and_progress_and_resume_advance(student_client, db):
    course, lessons, _ = make_course(db, lessons=4)
    student_client.post(f"/api/v1/courses/{course.id}/enroll")

    first = student_client.post(f"/api/v1/lessons/{lessons[0].id}/complete").json()
    again = student_client.post(f"/api/v1/lessons/{lessons[0].id}/complete").json()
    assert first == again
    assert first["completed_lessons"] == 1 and first["percent"] == 25
    assert first["resume_lesson_id"] == str(lessons[1].id)

    resume = student_client.get(f"/api/v1/courses/{course.id}/resume").json()
    assert resume["resume_lesson_id"] == str(lessons[1].id)


def test_finishing_every_lesson_completes_enrollment(student_client, db):
    course, lessons, _ = make_course(db, lessons=2)
    student_client.post(f"/api/v1/courses/{course.id}/enroll")
    for lesson in lessons:
        res = student_client.post(f"/api/v1/lessons/{lesson.id}/complete").json()
    assert res["percent"] == 100 and res["resume_lesson_id"] is None
    enrollments = student_client.get("/api/v1/me/enrollments").json()
    mine = next(e for e in enrollments if e["course_id"] == str(course.id))
    assert mine["completed_at"] is not None


def test_enrolling_twice_is_harmless(student_client, db):
    course, _, _ = make_course(db)
    assert student_client.post(f"/api/v1/courses/{course.id}/enroll").status_code == 201
    assert student_client.post(f"/api/v1/courses/{course.id}/enroll").status_code == 201
    enrollments = student_client.get("/api/v1/me/enrollments").json()
    assert sum(1 for e in enrollments if e["course_id"] == str(course.id)) == 1


def test_cannot_enroll_in_draft_course(student_client, db):
    course, _, _ = make_course(db, status="draft")
    assert student_client.post(f"/api/v1/courses/{course.id}/enroll").status_code == 404


def test_premium_course_needs_active_subscription(student_client, db):
    course, _, _ = make_course(db, is_free=False)
    res = student_client.post(f"/api/v1/courses/{course.id}/enroll")
    assert res.status_code == 403 and res.json()["error"]["code"] == "premium_required"

    plan = Plan(key=f"p-{uuid.uuid4().hex[:6]}", name="Premium", price_minor=49900, currency="PKR", interval="month")
    db.add(plan)
    db.flush()
    db.add(
        Subscription(
            user_id=student_client.user_id, plan_id=plan.id, status="active",
            starts_at=datetime.now(UTC), expires_at=datetime.now(UTC) + timedelta(days=30),
        )
    )
    db.commit()
    assert student_client.post(f"/api/v1/courses/{course.id}/enroll").status_code == 201


def test_expired_subscription_blocks_premium_lessons(student_client, db):
    course, lessons, _ = make_course(db, is_free=False)
    plan = Plan(key=f"p-{uuid.uuid4().hex[:6]}", name="Premium", price_minor=49900, currency="PKR", interval="month")
    db.add(plan)
    db.flush()
    sub = Subscription(
        user_id=student_client.user_id, plan_id=plan.id, status="active",
        starts_at=datetime.now(UTC) - timedelta(days=40),
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )
    db.add(sub)
    db.commit()
    student_client.post(f"/api/v1/courses/{course.id}/enroll")
    assert student_client.get(f"/api/v1/lessons/{lessons[0].id}").status_code == 200

    sub.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    assert student_client.get(f"/api/v1/lessons/{lessons[0].id}").status_code == 403


def test_unpublished_lesson_is_not_found_even_when_enrolled(student_client, db):
    course, lessons, _ = make_course(db, lessons=2)
    student_client.post(f"/api/v1/courses/{course.id}/enroll")
    lessons[1].status = "draft"
    db.commit()
    assert student_client.get(f"/api/v1/lessons/{lessons[1].id}").status_code == 404


def test_unpublishing_a_lesson_never_pushes_percent_over_100(student_client, db):
    course, lessons, _ = make_course(db, lessons=2)
    student_client.post(f"/api/v1/courses/{course.id}/enroll")
    for lesson in lessons:
        student_client.post(f"/api/v1/lessons/{lesson.id}/complete")
    lessons[1].status = "draft"
    db.commit()
    mine = next(e for e in student_client.get("/api/v1/me/enrollments").json() if e["course_id"] == str(course.id))
    assert mine["total_lessons"] == 1 and mine["percent"] == 100


def test_bookmarks_add_list_remove(student_client, db):
    course, lessons, _ = make_course(db)
    student_client.post(f"/api/v1/courses/{course.id}/enroll")
    url = f"/api/v1/lessons/{lessons[0].id}/bookmark"
    assert student_client.put(url).status_code == 204
    assert student_client.put(url).status_code == 204  # repeat is fine
    listed = student_client.get("/api/v1/me/bookmarks").json()
    assert [b["lesson_id"] for b in listed] == [str(lessons[0].id)]
    assert student_client.delete(url).status_code == 204
    assert student_client.get("/api/v1/me/bookmarks").json() == []


def test_save_position_roundtrip(student_client, db):
    course, lessons, _ = make_course(db)
    student_client.post(f"/api/v1/courses/{course.id}/enroll")
    assert student_client.put(f"/api/v1/lessons/{lessons[0].id}/position", json={"position": 42}).status_code == 204
    assert student_client.get(f"/api/v1/lessons/{lessons[0].id}").json()["last_position"] == 42
    assert student_client.put(f"/api/v1/lessons/{lessons[0].id}/position", json={"position": -1}).status_code == 422


def test_dashboard_reports_only_real_activity(student_client, db):
    empty = student_client.get("/api/v1/me/dashboard").json()
    assert empty == {
        "enrollments": [],
        "completed_lessons_total": 0,
        "streak_days": 0,
        "quiz_summary": {"attempts": 0, "passed": 0, "average_percent": None},
    }

    course, lessons, _ = make_course(db, lessons=2)
    student_client.post(f"/api/v1/courses/{course.id}/enroll")
    student_client.post(f"/api/v1/lessons/{lessons[0].id}/complete")
    dash = student_client.get("/api/v1/me/dashboard").json()
    assert dash["completed_lessons_total"] == 1 and dash["streak_days"] == 1
    assert dash["enrollments"][0]["percent"] == 50


def test_students_cannot_see_each_others_progress(student_client, client_factory, db):
    course, lessons, _ = make_course(db)
    student_client.post(f"/api/v1/courses/{course.id}/enroll")
    student_client.post(f"/api/v1/lessons/{lessons[0].id}/complete")

    from app.core.security import hash_password
    from app.models.identity import Profile
    from app.services.auth import get_or_create_role

    other = Profile(
        email=f"o-{uuid.uuid4().hex[:6]}@example.com", password_hash=hash_password("a-good-password"),
        display_name="Other", email_verified_at=datetime.now(UTC),
    )
    other.roles = [get_or_create_role(db, "student")]
    db.add(other)
    db.commit()
    c2 = client_factory()
    c2.post("/api/v1/auth/login", json={"email": other.email, "password": "a-good-password"})
    assert c2.get("/api/v1/me/enrollments").json() == []
    assert c2.get(f"/api/v1/courses/{course.id}/resume").status_code == 403


def test_course_detail_lists_only_published_quiz_titles(client, db):
    from app.models.assessment import Quiz

    course, _, _ = make_course(db)
    db.add_all(
        [
            Quiz(course_id=course.id, title="Visible quiz", status="published"),
            Quiz(course_id=course.id, title="Hidden draft", status="draft"),
        ]
    )
    db.commit()
    body = client.get(f"/api/v1/courses/{course.slug}").json()
    assert [q["title"] for q in body["quizzes"]] == ["Visible quiz"]
    assert "Hidden draft" not in str(body)
