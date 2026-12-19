import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core import security
from app.core.config import Settings, settings


def test_password_hash_roundtrip():
    stored = security.hash_password("correct horse battery")
    assert stored.startswith("scrypt$")
    assert security.verify_password("correct horse battery", stored)


def test_wrong_password_rejected():
    stored = security.hash_password("correct horse battery")
    assert not security.verify_password("wrong password", stored)


def test_hashes_are_salted():
    assert security.hash_password("same") != security.hash_password("same")


@pytest.mark.parametrize("bad", ["", "plain", "scrypt$1$2", "bcrypt$a$b$c$d$e", "scrypt$x$y$z$!!$!!"])
def test_malformed_stored_hash_is_rejected_not_raised(bad):
    assert security.verify_password("anything", bad) is False


def test_access_token_roundtrip():
    uid = uuid.uuid4()
    payload = security.decode_access_token(security.create_access_token(uid, ["student"]))
    assert payload["sub"] == str(uid)
    assert payload["roles"] == ["student"]


def test_expired_access_token_rejected():
    old = datetime.now(UTC) - timedelta(hours=2)
    token = security.create_access_token(uuid.uuid4(), ["student"], now=old)
    with pytest.raises(jwt.ExpiredSignatureError):
        security.decode_access_token(token)


def test_token_signed_with_other_key_rejected():
    forged = jwt.encode(
        {"sub": str(uuid.uuid4()), "type": "access", "exp": 9999999999}, "another-secret-key-of-32-bytes-min!", "HS256"
    )
    with pytest.raises(jwt.InvalidSignatureError):
        security.decode_access_token(forged)


def test_alg_none_token_rejected():
    unsigned = jwt.encode({"sub": str(uuid.uuid4()), "type": "access", "exp": 9999999999}, None, algorithm="none")
    with pytest.raises(jwt.InvalidTokenError):
        security.decode_access_token(unsigned)


def test_non_access_token_type_rejected():
    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "type": "refresh", "exp": 9999999999}, settings.secret_key, algorithm="HS256"
    )
    with pytest.raises(jwt.InvalidTokenError):
        security.decode_access_token(token)


def test_opaque_tokens_are_unique_and_hash_is_stable():
    a, b = security.generate_opaque_token(), security.generate_opaque_token()
    assert a != b and len(a) >= 40
    assert security.hash_token(a) == security.hash_token(a)
    assert security.hash_token(a) != security.hash_token(b)
    assert a not in security.hash_token(a)


def test_production_rejects_default_secret():
    with pytest.raises(ValueError):
        Settings(app_env="production", secret_key="change-me", cookie_secure=True, email_backend="smtp")


def test_production_requires_secure_cookies_and_real_email():
    good_secret = "x" * 40
    with pytest.raises(ValueError):
        Settings(app_env="production", secret_key=good_secret, cookie_secure=False, email_backend="smtp")
    with pytest.raises(ValueError):
        Settings(app_env="production", secret_key=good_secret, cookie_secure=True, email_backend="console")
    Settings(app_env="production", secret_key=good_secret, cookie_secure=True, email_backend="smtp")
