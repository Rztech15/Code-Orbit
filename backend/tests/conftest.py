"""Fixtures for API tests. They need FastAPI, SQLAlchemy and a real PostgreSQL database.

Set TEST_DATABASE_URL to an empty, disposable database, for example:
    TEST_DATABASE_URL=postgresql+psycopg://codeorbit:change-me@localhost:5432/codeorbit_test pytest

Without it, the API tests are skipped (the pure-logic tests in test_security.py still run).
"""

import os
from datetime import UTC

import pytest

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL")


def pytest_collection_modifyitems(config, items):
    if TEST_DB_URL:
        return
    skip = pytest.mark.skip(reason="TEST_DATABASE_URL not set (API tests need PostgreSQL)")
    for item in items:
        if "_api" in item.nodeid:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def client_factory():
    pytest.importorskip("fastapi")
    pytest.importorskip("sqlalchemy")
    os.environ["DATABASE_URL"] = TEST_DB_URL  # must be set before app modules are imported

    from fastapi.testclient import TestClient

    from app.core.db import engine
    from app.main import app
    from app.models import Base

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    # Browsers send Origin on writes and the server checks it, so test clients do too.
    yield lambda: TestClient(app, headers={"origin": "http://localhost:5173"})
    Base.metadata.drop_all(engine)


@pytest.fixture(autouse=True)
def _rate_limits_off(request, monkeypatch):
    """Many tests log in from one address, so limits are off unless a test asks for them."""
    if TEST_DB_URL and "limits_on" not in request.keywords:
        from app.core.config import settings

        monkeypatch.setattr(settings, "rate_limit_enabled", False)


@pytest.fixture()
def client(client_factory):
    return client_factory()


@pytest.fixture()
def db(client_factory):
    from app.core.db import SessionLocal

    with SessionLocal() as session:
        yield session


@pytest.fixture()
def student_client(client_factory, db):
    """A TestClient logged in as a fresh, verified student. `.user_id` holds the profile id."""
    import uuid
    from datetime import datetime

    from app.core.security import hash_password
    from app.models.identity import Profile
    from app.services.auth import get_or_create_role

    email = f"student-{uuid.uuid4().hex[:8]}@example.com"
    user = Profile(
        email=email,
        password_hash=hash_password("a-good-password"),
        display_name="Student",
        email_verified_at=datetime.now(UTC),
    )
    user.roles = [get_or_create_role(db, "student")]
    db.add(user)
    db.commit()

    client = client_factory()
    res = client.post("/api/v1/auth/login", json={"email": email, "password": "a-good-password"})
    assert res.status_code == 200, res.text
    client.user_id = user.id
    return client


@pytest.fixture()
def sent_emails(monkeypatch):
    """Capture outgoing emails so tests can read verification and reset links."""
    sent: list[dict] = []

    def fake_send(to: str, subject: str, body: str) -> None:
        sent.append({"to": to, "subject": subject, "body": body})

    monkeypatch.setattr("app.services.auth.send_email", fake_send)
    return sent
