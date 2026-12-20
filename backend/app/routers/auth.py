from datetime import timedelta

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import record
from ..config import Settings
from ..db import as_utc, utcnow
from ..deps import client_ip, get_current_user, get_db, get_settings
from ..models import RefreshToken, User
from ..schemas import LoginIn, user_out
from ..security import (
    create_access_token,
    hash_refresh_token,
    new_refresh_token,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])
REFRESH_COOKIE = "tb_refresh"
REFRESH_PATH = "/api/v1/auth"


def _issue_tokens(db: Session, user: User, response: Response, settings: Settings) -> dict:
    now = utcnow()
    refresh = new_refresh_token()
    db.add(RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(refresh),
        expires_at=now + timedelta(hours=settings.refresh_ttl_h),
    ))
    response.set_cookie(
        REFRESH_COOKIE,
        refresh,
        max_age=settings.refresh_ttl_h * 3600,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="strict",
        path=REFRESH_PATH,
    )
    access = create_access_token(
        user_id=user.id,
        role=user.role,
        site_id=user.site_id,
        now=now,
        ttl_min=settings.access_ttl_min,
        secret=settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    return {
        "access_token": access,
        "token_type": "bearer",
        "expires_in": settings.access_ttl_min * 60,
        "user": user_out(user),
    }


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response,
          db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    now = utcnow()
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    ip = client_ip(request)

    if user is None or not user.active:
        record(db, action="login.failure", object_type="user", ip_address=ip,
               details={"reason": "unknown_or_inactive"})
        db.commit()
        raise HTTPException(401, "invalid credentials")

    locked_until = as_utc(user.locked_until)
    if locked_until and locked_until > now:
        raise HTTPException(423, "account temporarily locked")

    if not verify_password(user.password_hash, body.password):
        user.failed_login_count += 1
        if user.failed_login_count >= settings.lockout_attempts:
            user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
            user.failed_login_count = 0
        record(db, action="login.failure", object_type="user", object_id=user.id,
               actor=user, ip_address=ip, details={"reason": "bad_password"})
        db.commit()
        raise HTTPException(401, "invalid credentials")

    user.failed_login_count = 0
    user.locked_until = None
    record(db, action="login.success", object_type="user", object_id=user.id, actor=user, ip_address=ip)
    body_out = _issue_tokens(db, user, response, settings)
    db.commit()
    return body_out


@router.post("/refresh")
def refresh(response: Response,
            tb_refresh: str | None = Cookie(default=None),
            db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    if not tb_refresh:
        raise HTTPException(401, "no refresh token")
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(tb_refresh)))
    if row is None or row.revoked_at is not None or as_utc(row.expires_at) <= utcnow():
        raise HTTPException(401, "refresh token invalid")
    user = db.get(User, row.user_id)
    if user is None or not user.active:
        raise HTTPException(401, "account inactive")
    row.revoked_at = utcnow()  # rotate: each refresh token is single-use
    body_out = _issue_tokens(db, user, response, settings)
    db.commit()
    return body_out


@router.post("/logout", status_code=204)
def logout(response: Response,
           tb_refresh: str | None = Cookie(default=None),
           db: Session = Depends(get_db)):
    if tb_refresh:
        row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(tb_refresh)))
        if row and row.revoked_at is None:
            row.revoked_at = utcnow()
            db.commit()
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_PATH)
    return Response(status_code=204)


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return user_out(user)
