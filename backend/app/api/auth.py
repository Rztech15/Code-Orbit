from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import ACCESS_COOKIE, REFRESH_COOKIE
from app.core.config import settings
from app.core.db import get_db
from app.core.errors import unauthorized
from app.core.http_security import request_ip
from app.schemas.auth import (
    ForgotPasswordIn,
    LoginIn,
    MessageOut,
    RegisterIn,
    ResetPasswordIn,
    VerifyEmailIn,
)
from app.services import auth as auth_service
from app.services.ratelimit import enforce

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_ip(request: Request) -> str | None:
    return request_ip(request, settings.trusted_proxies)


def _set_auth_cookies(response: Response, access: str, refresh: str) -> None:
    common = {"httponly": True, "secure": settings.cookie_secure, "samesite": settings.cookie_samesite}
    response.set_cookie(ACCESS_COOKIE, access, max_age=settings.access_token_minutes * 60, path="/", **common)
    # The refresh cookie is only sent to the auth endpoints.
    response.set_cookie(
        REFRESH_COOKIE,
        refresh,
        max_age=settings.refresh_token_days * 86400,
        path=f"{settings.api_prefix}/auth",
        **common,
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path=f"{settings.api_prefix}/auth")


@router.post("/register", status_code=201, response_model=MessageOut)
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)) -> MessageOut:
    enforce("register_ip", _client_ip(request))
    auth_service.register_user(db, body.email, body.password, body.display_name)
    return MessageOut(message="Account created. Check your email to verify your address.")


@router.post("/verify-email", response_model=MessageOut)
def verify_email(body: VerifyEmailIn, request: Request, db: Session = Depends(get_db)) -> MessageOut:
    enforce("verify_email_ip", _client_ip(request))
    auth_service.verify_email(db, body.token)
    return MessageOut(message="Email verified. You can log in now.")


@router.post("/login", response_model=MessageOut)
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)) -> MessageOut:
    ip = _client_ip(request)
    enforce("login_ip", ip)
    enforce("login_ip_email", ip, body.email)
    enforce("login_email", body.email)
    user = auth_service.authenticate(db, body.email, body.password)
    access, refresh = auth_service.start_session(db, user, request.headers.get("user-agent"), ip)
    _set_auth_cookies(response, access, refresh)
    return MessageOut(message="Logged in")


@router.post("/refresh", response_model=MessageOut)
def refresh(request: Request, response: Response, db: Session = Depends(get_db)) -> MessageOut:
    enforce("refresh_ip", _client_ip(request))
    token = request.cookies.get(REFRESH_COOKIE)
    if not token:
        raise unauthorized("Session is not valid")
    access, new_refresh = auth_service.rotate_session(
        db, token, request.headers.get("user-agent"), _client_ip(request)
    )
    _set_auth_cookies(response, access, new_refresh)
    return MessageOut(message="Session refreshed")


@router.post("/logout", response_model=MessageOut)
def logout(request: Request, response: Response, db: Session = Depends(get_db)) -> MessageOut:
    token = request.cookies.get(REFRESH_COOKIE)
    if token:
        auth_service.revoke_session(db, token)
    _clear_auth_cookies(response)
    return MessageOut(message="Logged out")


@router.post("/forgot-password", status_code=202, response_model=MessageOut)
def forgot_password(body: ForgotPasswordIn, request: Request, db: Session = Depends(get_db)) -> MessageOut:
    enforce("forgot_ip", _client_ip(request))
    enforce("forgot_email", body.email)
    auth_service.request_password_reset(db, body.email)
    return MessageOut(message="If that email is registered, a reset link has been sent.")


@router.post("/reset-password", response_model=MessageOut)
def reset_password(body: ResetPasswordIn, request: Request, db: Session = Depends(get_db)) -> MessageOut:
    enforce("reset_ip", _client_ip(request))
    auth_service.reset_password(db, body.token, body.new_password)
    return MessageOut(message="Password updated. Log in with your new password.")
