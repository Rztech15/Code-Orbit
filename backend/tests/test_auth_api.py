import re
import uuid


def _email() -> str:
    return f"user-{uuid.uuid4().hex[:8]}@example.com"


def _token_from(sent_emails) -> str:
    return re.search(r"token=([\w-]+)", sent_emails[-1]["body"]).group(1)


def _register(client, email, password="a-good-password"):
    return client.post("/api/v1/auth/register", json={"email": email, "password": password, "display_name": "Test"})


def _verified_login(client, sent_emails, email, password="a-good-password"):
    assert _register(client, email, password).status_code == 201
    assert client.post("/api/v1/auth/verify-email", json={"token": _token_from(sent_emails)}).status_code == 200
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def test_register_rejects_duplicate_email_case_insensitively(client, sent_emails):
    email = _email()
    assert _register(client, email).status_code == 201
    assert _register(client, email.upper()).status_code == 409


def test_register_rejects_short_password(client, sent_emails):
    assert _register(client, _email(), "short").status_code == 422


def test_login_blocked_until_email_verified(client, sent_emails):
    email = _email()
    _register(client, email)
    res = client.post("/api/v1/auth/login", json={"email": email, "password": "a-good-password"})
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "email_not_verified"


def test_login_wrong_password_and_unknown_email_look_the_same(client, sent_emails):
    email = _email()
    _verified_login(client, sent_emails, email)
    wrong = client.post("/api/v1/auth/login", json={"email": email, "password": "nope-nope-nope"})
    unknown = client.post("/api/v1/auth/login", json={"email": _email(), "password": "nope-nope-nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_full_session_flow_me_refresh_logout(client, sent_emails):
    res = _verified_login(client, sent_emails, _email())
    assert res.status_code == 200
    set_cookie = " ".join(res.headers.get_list("set-cookie")).lower()
    assert "httponly" in set_cookie

    me = client.get("/api/v1/me")
    assert me.status_code == 200 and me.json()["roles"] == ["student"]

    assert client.post("/api/v1/auth/refresh").status_code == 200
    assert client.get("/api/v1/me").status_code == 200

    assert client.post("/api/v1/auth/logout").status_code == 200
    client.cookies.clear()
    assert client.get("/api/v1/me").status_code == 401


def test_me_requires_authentication(client):
    assert client.get("/api/v1/me").status_code == 401


def test_rotated_refresh_token_reuse_revokes_sessions(client_factory, sent_emails):
    attacker = client_factory()
    _verified_login(attacker, sent_emails, _email())
    stolen = attacker.cookies.get("refresh_token", path="/api/v1/auth")
    assert attacker.post("/api/v1/auth/refresh").status_code == 200  # rotates; stolen token is now spent

    replay = client_factory()
    replay.cookies.set("refresh_token", stolen, path="/api/v1/auth")
    assert replay.post("/api/v1/auth/refresh").status_code == 401
    # The legitimate session was also revoked as a precaution.
    assert attacker.post("/api/v1/auth/refresh").status_code == 401


def test_password_reset_flow_revokes_sessions_and_token_is_single_use(client, sent_emails):
    email = _email()
    _verified_login(client, sent_emails, email)
    assert client.post("/api/v1/auth/forgot-password", json={"email": email}).status_code == 202
    token = _token_from(sent_emails)

    ok = client.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "brand-new-password"})
    assert ok.status_code == 200
    again = client.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "another-password"})
    assert again.status_code == 400

    assert client.post("/api/v1/auth/refresh").status_code == 401  # old session revoked
    login = client.post("/api/v1/auth/login", json={"email": email, "password": "brand-new-password"})
    assert login.status_code == 200


def test_forgot_password_does_not_reveal_unknown_emails(client, sent_emails):
    before = len(sent_emails)
    res = client.post("/api/v1/auth/forgot-password", json={"email": _email()})
    assert res.status_code == 202 and len(sent_emails) == before


def test_students_cannot_reach_admin_only_dependency(client, sent_emails):
    from fastapi import Depends

    from app.api.deps import require_admin
    from app.main import app

    @app.get("/api/v1/_test/admin-only")
    def admin_only(_=Depends(require_admin)):
        return {"ok": True}

    _verified_login(client, sent_emails, _email())
    assert client.get("/api/v1/_test/admin-only").status_code == 403
