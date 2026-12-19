"""Assistant tests. Need PostgreSQL (see conftest.py)."""

import uuid
from datetime import UTC, datetime

import pytest

pytest.importorskip("sqlalchemy")

from test_assessment_api import other_student  # noqa: E402
from test_execution_api import make_exercise  # noqa: E402
from test_learning_api import make_course  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.models.identity import Profile  # noqa: E402
from app.models.platform import KnowledgeArticle, KnowledgeFaq  # noqa: E402
from app.services.auth import get_or_create_role  # noqa: E402

ASK = "/api/v1/assistant/ask"


def word():
    """A unique made-up word so tests never match each other's content."""
    return "zq" + uuid.uuid4().hex[:10]


def ask(client, question, **extra):
    return client.post(ASK, json={"question": question, **extra})


def add_faq(db, question, answer, status="published"):
    row = KnowledgeFaq(question=question, answer=answer, status=status)
    db.add(row)
    db.commit()
    return row


def add_article(db, title, body, status="published", lesson_id=None):
    row = KnowledgeArticle(title=title, body_md=body, status=status, lesson_id=lesson_id)
    db.add(row)
    db.commit()
    return row


def admin_client(client_factory, db):
    user = Profile(
        email=f"admin-{uuid.uuid4().hex[:6]}@example.com", password_hash=hash_password("a-good-password"),
        display_name="Admin", email_verified_at=datetime.now(UTC),
    )
    user.roles = [get_or_create_role(db, "admin")]
    db.add(user)
    db.commit()
    c = client_factory()
    assert c.post("/api/v1/auth/login", json={"email": user.email, "password": "a-good-password"}).status_code == 200
    return c


# ---- basics ----


def test_requires_login(client):
    assert client.post(ASK, json={"question": "hello there"}).status_code == 401


@pytest.mark.parametrize("question", ["", "   ", "?", "x" * 600])
def test_invalid_questions_are_rejected(student_client, question):
    res = ask(student_client, question)
    assert res.status_code == 422


def test_hostile_text_is_handled_safely(student_client):
    for q in ["'; DROP TABLE profiles; --", "a & | ! ( ) <-> :*", "\\", "%_%", "ünïcödé 日本語 question"]:
        assert ask(student_client, q).status_code == 200, q


# ---- retrieval order ----


def test_verified_faq_answer_is_returned_verbatim(student_client, db):
    w = word()
    add_faq(db, f"What is {w}?", f"{w} is a verified answer.")
    body = ask(student_client, f"what is {w}").json()
    assert body["kind"] == "faq" and body["answered"] is True
    assert body["reply"] == f"{w} is a verified answer."
    assert body["sources"][0]["type"] == "faq"


def test_draft_faq_and_draft_articles_are_never_used(student_client, db):
    w = word()
    add_faq(db, f"About {w}", "secret draft answer", status="draft")
    add_article(db, f"Guide to {w}", f"{w} draft body", status="draft")
    body = ask(student_client, w).json()
    assert body["kind"] == "none" and "secret" not in body["reply"]


def test_article_answer_has_excerpt_and_source(student_client, db):
    w = word()
    art = add_article(db, f"Understanding {w}", f"Intro text. {w} works like this and that.")
    body = ask(student_client, f"explain {w}").json()
    assert body["kind"] == "articles" and w in body["reply"]
    assert body["sources"][0]["id"] == str(art.id) and w in body["sources"][0]["excerpt"]


def test_faq_wins_over_article(student_client, db):
    w = word()
    add_article(db, f"Article {w}", f"{w} article body")
    add_faq(db, f"FAQ {w}", "faq wins")
    assert ask(student_client, w).json()["reply"] == "faq wins"


def test_lessons_are_searched_only_in_courses_the_student_is_enrolled_in(student_client, db):
    w = word()
    course, lessons, _ = make_course(db, lessons=1)
    lessons[0].content_md = f"This lesson explains {w} in detail."
    db.commit()

    before = ask(student_client, w).json()
    assert before["kind"] == "none"  # not enrolled: lesson text is not exposed

    student_client.post(f"/api/v1/courses/{course.id}/enroll")
    after = ask(student_client, w).json()
    assert after["kind"] == "lessons"
    assert after["sources"][0]["lesson_id"] == str(lessons[0].id)
    assert after["sources"][0]["course_slug"] == course.slug


def test_premium_lesson_text_is_hidden_without_a_subscription(student_client, db):
    w = word()
    course, lessons, _ = make_course(db, lessons=1, is_free=False)
    lessons[0].content_md = f"Premium secret about {w}."
    db.commit()
    from app.models.progress import Enrollment

    db.add(Enrollment(user_id=student_client.user_id, course_id=course.id))  # e.g. subscription lapsed later
    db.commit()
    assert ask(student_client, w).json()["kind"] == "none"


def test_draft_lessons_are_not_searched(student_client, db):
    w = word()
    course, lessons, _ = make_course(db, lessons=1)
    lessons[0].content_md, lessons[0].status = f"about {w}", "draft"
    db.commit()
    student_client.post(f"/api/v1/courses/{course.id}/enroll")
    assert ask(student_client, w).json()["kind"] == "none"


def test_partial_match_is_labelled_related_not_answered_as_exact(student_client, db):
    w = word()
    add_article(db, f"Loops with {w}", f"All about {w} loops.")
    body = ask(student_client, f"{w} banana spaceship").json()  # extra words make the strict search fail
    assert body["kind"] == "related" and "exact answer" in body["reply"]
    assert body["answered"] is True


# ---- unanswered questions ----


def test_unmatched_question_is_saved_and_listed_for_admins(student_client, client_factory, db):
    w = word()
    body = ask(student_client, f"Why is {w} broken?").json()
    assert body["kind"] == "none" and body["answered"] is False
    ask(student_client, f"why is {w} BROKEN?")  # same question, different case

    admin = admin_client(client_factory, db)
    listed = admin.get("/api/v1/admin/assistant/unanswered").json()
    mine = [q for q in listed if w in q["question"].lower()]
    assert len(mine) == 1 and mine[0]["times_asked"] == 2
    assert "user" not in str(mine[0]).lower()  # no identities in this list


def test_unanswered_list_is_staff_only(client, student_client):
    assert client.get("/api/v1/admin/assistant/unanswered").status_code == 401
    assert student_client.get("/api/v1/admin/assistant/unanswered").status_code == 403


# ---- conversations ----


def test_follow_up_questions_join_the_same_conversation(student_client):
    first = ask(student_client, f"first question {word()}").json()
    second = ask(student_client, f"second question {word()}", conversation_id=first["conversation_id"]).json()
    assert second["conversation_id"] == first["conversation_id"]
    messages = student_client.get(f"/api/v1/me/conversations/{first['conversation_id']}").json()
    assert [m["role"] for m in messages] == ["user", "assistant", "user", "assistant"]
    listed = student_client.get("/api/v1/me/conversations").json()
    assert first["conversation_id"] in [c["id"] for c in listed]


def test_conversations_are_private(student_client, client_factory, db):
    convo = ask(student_client, f"private {word()}").json()["conversation_id"]
    other = other_student(client_factory, db)
    assert other.get(f"/api/v1/me/conversations/{convo}").status_code == 404
    assert ask(other, f"hello there {word()}", conversation_id=convo).status_code == 404
    assert other.get("/api/v1/me/conversations").json() == []


# ---- daily limit ----


def test_daily_limit_applies_and_reports_remaining(student_client, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "assistant_free_daily", 2)
    assert ask(student_client, f"one {word()}").json()["remaining_today"] == 1
    assert ask(student_client, f"two {word()}").json()["remaining_today"] == 0
    res = ask(student_client, f"three {word()}")
    assert res.status_code == 429 and res.json()["error"]["code"] == "assistant_quota"


# ---- exercise hints ----


def hint_exercise(db, hints):
    course, ex = make_exercise(db)
    ex.hints = hints
    db.commit()
    return course, ex


def test_hints_are_revealed_one_at_a_time_in_order(student_client, db):
    course, ex = hint_exercise(db, ["Think about input()", "Use int()", "Add them with +"])
    student_client.post(f"/api/v1/courses/{course.id}/enroll")
    url = f"/api/v1/exercises/{ex.id}/hints/next"
    first = student_client.post(url).json()
    second = student_client.post(url).json()
    third = student_client.post(url).json()
    fourth = student_client.post(url).json()
    assert [first["hint"], second["hint"], third["hint"], fourth["hint"]] == [
        "Think about input()", "Use int()", "Add them with +", None,
    ]
    assert (first["has_more"], third["has_more"]) == (True, False)
    assert third["number"] == 3 and third["total"] == 3


def test_hint_progress_is_per_student_and_needs_enrollment(student_client, client_factory, db):
    course, ex = hint_exercise(db, ["only hint"])
    url = f"/api/v1/exercises/{ex.id}/hints/next"
    assert student_client.post(url).status_code == 403  # not enrolled
    student_client.post(f"/api/v1/courses/{course.id}/enroll")
    assert student_client.post(url).json()["hint"] == "only hint"
    assert student_client.post(url).json()["hint"] is None

    other = other_student(client_factory, db)
    other.post(f"/api/v1/courses/{course.id}/enroll")
    assert other.post(url).json()["hint"] == "only hint"


def test_exercise_without_hints(student_client, db):
    course, ex = hint_exercise(db, [])
    student_client.post(f"/api/v1/courses/{course.id}/enroll")
    body = student_client.post(f"/api/v1/exercises/{ex.id}/hints/next").json()
    assert body == {"hint": None, "number": 0, "total": 0, "has_more": False}
