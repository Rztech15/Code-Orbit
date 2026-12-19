"""Manual Easypaisa payment tests. Need PostgreSQL (see conftest.py)."""

import uuid

import pytest

pytest.importorskip("sqlalchemy")

from datetime import UTC

from test_admin_api import build_course, make_user  # noqa: E402
from test_assistant_api import admin_client  # noqa: E402

A = "/api/v1/admin"
API = "/api/v1"
FAKE_NUMBER = "03000000000"  # placeholder, not a real account


@pytest.fixture()
def pay_on(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "payment_easypaisa_number", FAKE_NUMBER)
    monkeypatch.setattr(settings, "payment_account_title", "Test Account")


def tid():
    return "T" + uuid.uuid4().hex[:11].upper()


def make_plan(admin, interval="month", price=150000):
    res = admin.post(f"{A}/plans", json={"key": "p-" + uuid.uuid4().hex[:8], "name": "Premium", "price_minor": price,
                                          "currency": "PKR", "interval": interval})
    assert res.status_code == 201
    return res.json()


def pay(student, plan, txn=None, **extra):
    return student.post(f"{API}/payments", json={"plan_id": plan["id"], "transaction_id": txn or tid(), **extra})


# ---- plans and instructions ----


def test_plans_are_public_and_inactive_ones_are_hidden(client, client_factory, db):
    admin = admin_client(client_factory, db)
    plan = make_plan(admin)
    assert plan["id"] in [p["id"] for p in client.get(f"{API}/plans").json()]
    admin.patch(f"{A}/plans/{plan['id']}", json={"is_active": False})
    assert plan["id"] not in [p["id"] for p in client.get(f"{API}/plans").json()]


def test_plan_management_is_admin_only_and_validated(client_factory, db, student_client):
    assert student_client.post(f"{A}/plans", json={}).status_code == 403
    admin = admin_client(client_factory, db)
    base = {"key": "x-plan", "name": "X", "price_minor": 150000, "currency": "PKR", "interval": "month"}
    assert admin.post(f"{A}/plans", json={**base, "price_minor": 150050}).status_code == 422  # paisa
    assert admin.post(f"{A}/plans", json={**base, "price_minor": 0}).status_code == 422
    assert admin.post(f"{A}/plans", json={**base, "currency": "USD"}).status_code == 422
    assert admin.post(f"{A}/plans", json={**base, "interval": "week"}).status_code == 422


def test_instructions_need_login_and_show_nothing_when_payments_are_off(client, student_client):
    assert client.get(f"{API}/billing/instructions").status_code == 401
    off = student_client.get(f"{API}/billing/instructions").json()
    assert off["available"] is False and off["account_number"] == "" and off["steps"] == []


def test_instructions_when_configured(student_client, pay_on):
    body = student_client.get(f"{API}/billing/instructions").json()
    assert body["available"] and body["account_number"] == FAKE_NUMBER and any(FAKE_NUMBER in s for s in body["steps"])


def test_payment_is_refused_while_payments_are_off(client_factory, db, student_client):
    plan = make_plan(admin_client(client_factory, db))
    res = pay(student_client, plan)
    assert res.status_code == 503 and res.json()["error"]["code"] == "payments_unavailable"


# ---- submitting ----


def test_submit_records_the_plan_price_not_a_client_amount(client_factory, db, student_client, pay_on):
    plan = make_plan(admin_client(client_factory, db), price=250000)
    res = student_client.post(f"{API}/payments", json={"plan_id": plan["id"], "transaction_id": " ab12 cd34 ef56 ",
                                                      "amount_minor": 100})
    assert res.status_code == 422  # unknown field refused
    ok = pay(student_client, plan, " ab12 cd34 ef56 ")
    body = ok.json()
    assert ok.status_code == 201 and body["amount_minor"] == 250000 and body["status"] == "pending"
    assert body["provider_reference"] == "AB12CD34EF56"


@pytest.mark.parametrize("bad", ["12345", "", "abc-!", "x" * 40, "' OR 1=1 --"])
def test_bad_transaction_ids_are_refused(client_factory, db, student_client, pay_on, bad):
    plan = make_plan(admin_client(client_factory, db))
    assert pay(student_client, plan, bad).status_code == 422


def test_sender_number_is_normalized_and_checked(client_factory, db, student_client, pay_on):
    plan = make_plan(admin_client(client_factory, db))
    assert pay(student_client, plan, sender_number="12345").status_code == 422
    assert pay(student_client, plan, sender_number="+92 300 1234567").status_code == 201


def test_a_transaction_id_can_only_be_used_once(client_factory, db, student_client, pay_on):
    plan = make_plan(admin_client(client_factory, db))
    other = make_user(db, "student", client_factory)
    shared = tid()
    assert pay(student_client, plan, shared).status_code == 201
    assert pay(other, plan, shared.lower()).status_code == 409  # same payment cannot buy two accounts


def test_at_most_two_payments_wait_at_once(client_factory, db, student_client, pay_on):
    plan = make_plan(admin_client(client_factory, db))
    assert pay(student_client, plan).status_code == 201
    assert pay(student_client, plan).status_code == 201
    assert pay(student_client, plan).status_code == 409


def test_inactive_or_unknown_plans_cannot_be_bought(client_factory, db, student_client, pay_on):
    admin = admin_client(client_factory, db)
    plan = make_plan(admin)
    admin.patch(f"{A}/plans/{plan['id']}", json={"is_active": False})
    assert pay(student_client, plan).status_code == 409
    assert pay(student_client, {"id": str(uuid.uuid4())}).status_code == 404


# ---- admin review ----


def test_review_is_admin_only(client, student_client):
    assert client.get(f"{A}/payments").status_code == 401
    assert student_client.get(f"{A}/payments").status_code == 403
    assert student_client.post(f"{A}/payments/{uuid.uuid4()}/review", json={"outcome": "approved"}).status_code == 403


def premium_course(admin):
    course, _, _, lessons = build_course(admin, publish_lessons=True)
    admin.patch(f"{A}/courses/{course['id']}", json={"is_free": False})
    assert admin.post(f"{A}/courses/{course['id']}/publish").status_code == 200
    return course


def test_approval_unlocks_premium_content(client_factory, db, student_client, pay_on):
    admin = admin_client(client_factory, db)
    course = premium_course(admin)
    plan = make_plan(admin)
    student_client.post(f"{API}/courses/{course['id']}/enroll")  # enrolling is allowed; opening lessons is not
    lesson_id = admin.get(f"{A}/courses/{course['id']}").json()["modules"][0]["chapters"][0]["lessons"][0]["id"]
    assert student_client.get(f"{API}/lessons/{lesson_id}").status_code == 403

    payment = pay(student_client, plan).json()
    assert student_client.get(f"{API}/lessons/{lesson_id}").status_code == 403  # pending is not access
    assert student_client.get(f"{API}/me/subscription").json()["active"] is False

    done = admin.post(f"{A}/payments/{payment['id']}/review", json={"outcome": "approved"})
    assert done.status_code == 200 and done.json()["status"] == "approved"
    sub = student_client.get(f"{API}/me/subscription").json()
    assert sub["active"] is True and sub["plan_name"] == "Premium"
    assert student_client.get(f"{API}/lessons/{lesson_id}").status_code == 200


def test_rejection_needs_a_reason_and_grants_nothing(client_factory, db, student_client, pay_on):
    admin = admin_client(client_factory, db)
    plan = make_plan(admin)
    payment = pay(student_client, plan).json()
    assert admin.post(f"{A}/payments/{payment['id']}/review", json={"outcome": "rejected"}).status_code == 422
    assert admin.post(f"{A}/payments/{payment['id']}/review",
                      json={"outcome": "rejected", "reason": "No such transfer"}).status_code == 200
    assert student_client.get(f"{API}/me/subscription").json()["active"] is False
    mine = student_client.get(f"{API}/me/payments").json()[0]
    assert mine["status"] == "rejected" and mine["reason"] == "No such transfer"


def test_a_payment_is_decided_only_once(client_factory, db, student_client, pay_on):
    admin = admin_client(client_factory, db)
    payment = pay(student_client, make_plan(admin)).json()
    assert admin.post(f"{A}/payments/{payment['id']}/review", json={"outcome": "approved"}).status_code == 200
    again = admin.post(f"{A}/payments/{payment['id']}/review", json={"outcome": "approved"})
    assert again.status_code == 409  # double click cannot add a second month


def test_paying_early_extends_instead_of_wasting_time(client_factory, db, student_client, pay_on):
    admin = admin_client(client_factory, db)
    plan = make_plan(admin)
    for _ in range(2):
        p = pay(student_client, plan).json()
        admin.post(f"{A}/payments/{p['id']}/review", json={"outcome": "approved"})
    from datetime import datetime

    expires = datetime.fromisoformat(student_client.get(f"{API}/me/subscription").json()["expires_at"])
    days = (expires - datetime.now(UTC)).total_seconds() / 86400
    assert 59 < days <= 60


def test_admin_cannot_approve_their_own_payment(client_factory, db, pay_on):
    admin = admin_client(client_factory, db)
    payment = pay(admin, make_plan(admin)).json()
    assert admin.post(f"{A}/payments/{payment['id']}/review", json={"outcome": "approved"}).status_code == 422
    assert admin.get(f"{API}/me/subscription").json()["active"] is False


def test_admin_list_shows_oldest_first_with_sender_number(client_factory, db, student_client, pay_on):
    admin = admin_client(client_factory, db)
    plan = make_plan(admin)
    first = pay(student_client, plan, sender_number="0300 1234567").json()
    second = pay(student_client, plan).json()
    items = [p for p in admin.get(f"{A}/payments", params={"status": "pending"}).json() if p["id"] in (first["id"], second["id"])]
    assert [p["id"] for p in items] == [first["id"], second["id"]]
    assert items[0]["sender_number"] == "03001234567" and items[0]["student_name"]
    assert "sender_number" not in student_client.get(f"{API}/me/payments").text


def test_decisions_are_audited(client_factory, db, student_client, pay_on):
    admin = admin_client(client_factory, db)
    payment = pay(student_client, make_plan(admin)).json()
    admin.post(f"{A}/payments/{payment['id']}/review", json={"outcome": "approved"})
    logs = admin.get(f"{A}/audit-logs", params={"entity_type": "payment"}).json()["items"]
    assert any(l["action"] == "approve_payment" and l["entity_id"] == payment["id"] for l in logs)


def test_students_see_only_their_own_payments(client_factory, db, student_client, pay_on):
    admin = admin_client(client_factory, db)
    pay(student_client, make_plan(admin))
    other = make_user(db, "student", client_factory)
    assert other.get(f"{API}/me/payments").json() == []
