"""Authentication and authorization dependencies. Authorization is decided here, on the server."""

import uuid
from collections.abc import Callable

import jwt
from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import security
from app.core.db import get_db
from app.core.errors import forbidden, not_found, unauthorized
from app.models.identity import Profile
from app.models.learning import CourseInstructor

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"

ADMIN_ROLES = ("admin", "super_admin")


def _extract_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip() or None
    return request.cookies.get(ACCESS_COOKIE)


def get_current_user(request: Request, db: Session = Depends(get_db)) -> Profile:
    token = _extract_token(request)
    if not token:
        raise unauthorized()
    try:
        payload = security.decode_access_token(token)
        user_id = uuid.UUID(payload["sub"])
    except (jwt.InvalidTokenError, ValueError):
        raise unauthorized("Session is not valid or has expired") from None
    # Roles are read from the database, not trusted from the token, so role changes apply immediately.
    user = db.get(Profile, user_id)
    if user is None or not user.is_active:
        raise unauthorized("Session is not valid or has expired")
    return user


def require_roles(*allowed: str) -> Callable[[Profile], Profile]:
    def checker(user: Profile = Depends(get_current_user)) -> Profile:
        if not set(user.role_keys) & set(allowed):
            raise forbidden()
        return user

    return checker


require_admin = require_roles(*ADMIN_ROLES)
require_staff = require_roles("instructor", *ADMIN_ROLES)


def ensure_course_access(db: Session, user: Profile, course_id: uuid.UUID) -> None:
    """Admins may edit any course; instructors only courses assigned to them."""
    roles = set(user.role_keys)
    if roles & set(ADMIN_ROLES):
        return
    if "instructor" in roles:
        assigned = db.scalar(
            select(CourseInstructor).where(
                CourseInstructor.course_id == course_id, CourseInstructor.user_id == user.id
            )
        )
        if assigned is not None:
            return
        # Do not reveal whether the course exists.
        raise not_found()
    raise forbidden()
