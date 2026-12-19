"""Create the four roles and, optionally, a first super admin.

Usage (from backend/):
    python -m scripts.seed_roles
    SUPERADMIN_EMAIL=you@example.com SUPERADMIN_PASSWORD='...' python -m scripts.seed_roles
"""

import os
from datetime import UTC, datetime

from sqlalchemy import select

from app.core import security
from app.core.db import SessionLocal
from app.models.base import ROLE_KEYS
from app.models.identity import Profile
from app.services.auth import get_or_create_role, get_user_by_email, normalize_email


def main() -> None:
    with SessionLocal() as db:
        roles = {key: get_or_create_role(db, key) for key in ROLE_KEYS}
        db.commit()
        print(f"Roles ready: {', '.join(roles)}")

        email = os.environ.get("SUPERADMIN_EMAIL")
        password = os.environ.get("SUPERADMIN_PASSWORD")
        if not (email and password):
            return
        if get_user_by_email(db, email):
            print("Super admin email already exists; nothing changed.")
            return
        user = Profile(
            email=normalize_email(email),
            password_hash=security.hash_password(password),
            display_name="Super Admin",
            email_verified_at=datetime.now(UTC),
        )
        user.roles = [roles["super_admin"]]
        db.add(user)
        db.commit()
        print(f"Created super admin {user.email}")
        assert db.scalar(select(Profile).where(Profile.id == user.id))


if __name__ == "__main__":
    main()
