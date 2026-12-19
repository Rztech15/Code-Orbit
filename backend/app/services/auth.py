"""Authentication business logic. Routers call these; nothing here knows about HTTP."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import settings
from app.core.errors import AppError, bad_request, conflict, unauthorized
from app.models.identity import AuthToken, Profile, Role, UserSession
from app.services.email import send_email

VERIFY_EMAIL = "verify_email"
RESET_PASSWORD = "reset_password"
MIN_PASSWORD_LENGTH = 8


def _now() -> datetime:
    return datetime.now(UTC)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def check_password_strength(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise bad_request(f"Password must be at least {MIN_PASSWORD_LENGTH} characters", "weak_password")
    if len(password) > 128:
        raise bad_request("Password must be at most 128 characters", "weak_password")


def get_or_create_role(db: Session, key: str) -> Role:
    role = db.scalar(select(Role).where(Role.key == key))
    if role is None:
        role = Role(key=key)
        db.add(role)
        db.flush()
    return role


def get_user_by_email(db: Session, email: str) -> Profile | None:
    return db.scalar(select(Profile).where(func.lower(Profile.email) == normalize_email(email)))


# ---- Tokens for email verification and password reset ----


def _issue_auth_token(db: Session, user: Profile, purpose: str, lifetime: timedelta) -> str:
    # Invalidate older unused tokens for the same purpose.
    db.execute(
        update(AuthToken)
        .where(AuthToken.user_id == user.id, AuthToken.purpose == purpose, AuthToken.used_at.is_(None))
        .values(used_at=_now())
    )
    raw = security.generate_opaque_token()
    db.add(
        AuthToken(user_id=user.id, purpose=purpose, token_hash=security.hash_token(raw), expires_at=_now() + lifetime)
    )
    db.flush()
    return raw


def _consume_auth_token(db: Session, raw: str, purpose: str) -> Profile:
    token = db.scalar(
        select(AuthToken).where(AuthToken.token_hash == security.hash_token(raw), AuthToken.purpose == purpose)
    )
    if token is None or token.used_at is not None or token.expires_at <= _now():
        raise bad_request("This link is invalid or has expired", "invalid_token")
    token.used_at = _now()
    user = db.get(Profile, token.user_id)
    if user is None:
        raise bad_request("This link is invalid or has expired", "invalid_token")
    return user


def send_verification_email(db: Session, user: Profile) -> None:
    raw = _issue_auth_token(db, user, VERIFY_EMAIL, timedelta(hours=settings.email_token_hours))
    link = f"{settings.frontend_url}/verify-email?token={raw}"
    send_email(user.email, "Verify your CodeOrbit email", f"Welcome to CodeOrbit.\n\nVerify your email:\n{link}\n")


# ---- Registration and login ----


def register_user(db: Session, email: str, password: str, display_name: str) -> Profile:
    check_password_strength(password)
    email = normalize_email(email)
    if get_user_by_email(db, email) is not None:
        raise conflict("An account with this email already exists")

    user = Profile(email=email, password_hash=security.hash_password(password), display_name=display_name.strip())
    user.roles = [get_or_create_role(db, "student")]
    db.add(user)
    try:
        db.flush()
    except IntegrityError:  # concurrent registration with the same email
        db.rollback()
        raise conflict("An account with this email already exists") from None
    send_verification_email(db, user)
    db.commit()
    return user


def verify_email(db: Session, raw_token: str) -> Profile:
    user = _consume_auth_token(db, raw_token, VERIFY_EMAIL)
    if user.email_verified_at is None:
        user.email_verified_at = _now()
    db.commit()
    return user


def authenticate(db: Session, email: str, password: str) -> Profile:
    user = get_user_by_email(db, email)
    # Always run one password check so response time does not reveal whether the email exists.
    stored = user.password_hash if user else security.DUMMY_PASSWORD_HASH
    ok = security.verify_password(password, stored)
    if user is None or not ok or not user.is_active:
        raise unauthorized("Email or password is incorrect")
    if user.email_verified_at is None:
        raise AppError(403, "email_not_verified", "Verify your email before logging in")
    return user


def start_session(
    db: Session, user: Profile, user_agent: str | None, ip: str | None
) -> tuple[str, str]:
    """Create a refresh-token session. Returns (access_token, refresh_token)."""
    refresh = security.generate_opaque_token()
    db.add(
        UserSession(
            user_id=user.id,
            refresh_token_hash=security.hash_token(refresh),
            user_agent=(user_agent or "")[:300] or None,
            ip=ip,
            expires_at=_now() + timedelta(days=settings.refresh_token_days),
        )
    )
    user.last_login_at = _now()
    db.commit()
    return security.create_access_token(user.id, user.role_keys), refresh


def rotate_session(db: Session, refresh_token: str, user_agent: str | None, ip: str | None) -> tuple[str, str]:
    """Exchange a refresh token for a new pair. A reused (already rotated) token revokes the user's sessions."""
    session = db.scalar(
        select(UserSession).where(UserSession.refresh_token_hash == security.hash_token(refresh_token))
    )
    if session is None:
        raise unauthorized("Session is not valid")
    if session.revoked_at is not None:
        # Reuse of a rotated token suggests theft: end every session for this user.
        revoke_all_sessions(db, session.user_id)
        db.commit()
        raise unauthorized("Session is not valid")
    if session.expires_at <= _now():
        raise unauthorized("Session has expired")

    user = db.get(Profile, session.user_id)
    if user is None or not user.is_active:
        raise unauthorized("Session is not valid")

    session.revoked_at = _now()
    return start_session(db, user, user_agent, ip)


def revoke_session(db: Session, refresh_token: str) -> None:
    session = db.scalar(
        select(UserSession).where(UserSession.refresh_token_hash == security.hash_token(refresh_token))
    )
    if session is not None and session.revoked_at is None:
        session.revoked_at = _now()
        db.commit()


def revoke_all_sessions(db: Session, user_id: uuid.UUID) -> None:
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=_now())
    )


# ---- Password reset ----


def request_password_reset(db: Session, email: str) -> None:
    """Always returns normally so the API cannot be used to discover registered emails."""
    user = get_user_by_email(db, email)
    if user is None or not user.is_active:
        return
    raw = _issue_auth_token(db, user, RESET_PASSWORD, timedelta(minutes=settings.reset_token_minutes))
    link = f"{settings.frontend_url}/reset-password?token={raw}"
    send_email(user.email, "Reset your CodeOrbit password", f"Reset your password:\n{link}\n\nIgnore this if it was not you.\n")
    db.commit()


def reset_password(db: Session, raw_token: str, new_password: str) -> None:
    check_password_strength(new_password)
    user = _consume_auth_token(db, raw_token, RESET_PASSWORD)
    user.password_hash = security.hash_password(new_password)
    if user.email_verified_at is None:
        user.email_verified_at = _now()  # they proved control of the mailbox
    revoke_all_sessions(db, user.id)
    db.commit()


def change_password(db: Session, user: Profile, current_password: str, new_password: str) -> None:
    check_password_strength(new_password)
    if not security.verify_password(current_password, user.password_hash):
        raise bad_request("Current password is incorrect", "wrong_password")
    user.password_hash = security.hash_password(new_password)
    revoke_all_sessions(db, user.id)
    db.commit()
