from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models.identity import Profile
from app.schemas.auth import ChangePasswordIn, MessageOut, ProfileUpdateIn, UserOut
from app.services import auth as auth_service
from app.services.ratelimit import enforce

router = APIRouter(prefix="/me", tags=["me"])


def _to_out(user: Profile) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        theme_preference=user.theme_preference,
        email_verified=user.email_verified_at is not None,
        roles=user.role_keys,
    )


@router.get("", response_model=UserOut)
def read_me(user: Profile = Depends(get_current_user)) -> UserOut:
    return _to_out(user)


@router.patch("", response_model=UserOut)
def update_me(
    body: ProfileUpdateIn, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)
) -> UserOut:
    if body.display_name is not None:
        user.display_name = body.display_name.strip()
    if body.theme_preference is not None:
        user.theme_preference = body.theme_preference
    db.commit()
    return _to_out(user)


@router.post("/change-password", response_model=MessageOut)
def change_password(
    body: ChangePasswordIn, user: Profile = Depends(get_current_user), db: Session = Depends(get_db)
) -> MessageOut:
    enforce("change_password_user", str(user.id))
    auth_service.change_password(db, user, body.current_password, body.new_password)
    return MessageOut(message="Password changed. Other sessions were logged out.")
