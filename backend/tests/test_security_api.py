"""Rate limit, CSRF and header tests against the real app. Need PostgreSQL (see conftest.py)."""

import uuid

import pytest

pytest.importorskip("sqlalchemy")

API = "/api/v1"


def unique_email():
    return f"nobody-{uuid.uuid4().hex[:8]}@example.com"


# ---- headers and size ----


def test_security_headers_are_on_every_response(client):
    res = client.get(f"{API}/health")
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in res.headers["content-security-policy"]


def test_oversized_bodies_are_rejected(client, monkeypatch):
    res = client.post(f"{API}/auth/login", content=b"x" * (3 * 1024 * 1024), headers={"content-type": "application/json"})
    assert res.status_code == 413 and res.json()["error"]["code"] == "payload_too_large"
    assert res.headers["x-frame-options"] == "DENY"  # headers also on errors from middleware


# ---- CSRF ----


def test_cookie_session_cannot_be_used_from_another_site(student_client):
    evil = {"origin": "https://evil.example"}
    res = student_client.post(f"{API}/me/change-password", json={"current_password": "x", "new_password": "y"}, headers=evil)
    assert res.status_code == 403 and res.json()["error"]["code"] == "csrf_blocked"
    assert student_client.post(f"{API}/auth/logout", headers=evil).status_code == 403
    assert student_client.get(f"{API}/me", headers=evil).status_code == 200  # reads are unaffected


def test_cookie_write_without_origin_is_refused(student_client):
    student_client.headers.pop("origin", None)
    assert student_client.post(f"{API}/auth/logout").status_code == 403


def test_login_from_another_site_is_refused(client):
    res = client.post(f"{API}/auth/login", json={"email": unique_email(), "password": "whatever-pass"},
                      headers={"origin": "https://evil.example"})
    assert res.status_code == 403


def test_bearer_clients_do_not_need_an_origin(client_factory, db, student_client):
    token = student_client.cookies.get("access_token")
    plain = client_factory()
    plain.headers.pop("origin", None)
    assert plain.get(f"{API}/me", headers={"authorization": f"Bearer {token}"}).status_code == 200
    assert plain.post(f"{API}/auth/logout", headers={"authorization": f"Bearer {token}"}).status_code == 200


# ---- rate limits ----


@pytest.fixture()
def limits_on(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "rate_limit_enabled", True)


@pytest.mark.limits_on
def test_login_is_limited_per_account_and_place(client, limits_on):
    email = unique_email()
    codes = [client.post(f"{API}/auth/login", json={"email": email, "password": "wrong-password"}).status_code for _ in range(7)]
    assert codes[:5] == [401] * 5  # wrong password, not limited yet
    assert codes[5:] == [429, 429]
    res = client.post(f"{API}/auth/login", json={"email": email, "password": "wrong-password"})
    assert int(res.headers["retry-after"]) > 0 and res.json()["error"]["code"] == "rate_limited"


@pytest.mark.limits_on
def test_password_reset_requests_are_limited_without_revealing_accounts(client, limits_on):
    email = unique_email()
    codes = [client.post(f"{API}/auth/forgot-password", json={"email": email}).status_code for _ in range(4)]
    assert codes == [202, 202, 202, 429]  # same answer whether or not the account exists


@pytest.mark.limits_on
def test_registration_is_limited(client, limits_on):
    codes = [client.post(f"{API}/auth/register", json={"email": unique_email(), "password": "a-long-enough-pass-1",
                                                       "display_name": "T"}).status_code for _ in range(6)]
    assert codes[-1] == 429 and all(c == 201 for c in codes[:5])


@pytest.mark.limits_on
def test_public_certificate_verification_is_limited(client, limits_on):
    codes = [client.get(f"{API}/certificates/verify/CO-AAAA-AAAA-AAAA-AAAA").status_code for _ in range(32)]
    assert codes[0] == 404 and codes[-1] == 429


@pytest.mark.limits_on
def test_changing_password_is_limited_per_user(student_client, limits_on):
    codes = [student_client.post(f"{API}/me/change-password",
                                 json={"current_password": "wrong-one", "new_password": "a-new-long-pass-1"}).status_code
             for _ in range(7)]
    assert 429 in codes[5:] and 429 not in codes[:5]


def test_limits_are_off_in_tests_by_default(client):
    codes = {client.post(f"{API}/auth/login", json={"email": unique_email(), "password": "wrong-password"}).status_code for _ in range(8)}
    assert codes == {401}
