from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from ..config import Settings
from ..deps import client_ip, get_current_user, get_db, get_settings
from ..errors import Locked
from ..models import User
from ..schemas import LoginIn, RegisterIn, user_out
from ..services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])
REFRESH_COOKIE = "tb_refresh"
REFRESH_PATH = "/api/v1/auth"


def _session_body(user: User, access: str, settings: Settings) -> dict:
    return {
        "access_token": access,
        "token_type": "bearer",
        "expires_in": settings.access_ttl_min * 60,
        "user": user_out(user),
    }


def _set_refresh_cookie(response: Response, raw: str, settings: Settings) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        raw,
        max_age=settings.refresh_ttl_h * 3600,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="strict",
        path=REFRESH_PATH,
    )


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response,
          db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    try:
        user, raw = auth_service.authenticate(db, settings, body.email, body.password, client_ip(request))
    except auth_service.InvalidCredentials as exc:
        raise HTTPException(401, "invalid credentials") from exc
    except auth_service.PendingApproval as exc:
        raise HTTPException(403, "this account is not active. Ask your site administrator to approve it") from exc
    except Locked as exc:
        raise HTTPException(423, exc.detail) from exc
    _set_refresh_cookie(response, raw, settings)
    return _session_body(user, auth_service.access_token_for(user, settings), settings)


@router.post("/register", status_code=202)
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    """Request an account. It stays inactive until a site administrator approves it."""
    auth_service.request_account(db, email=body.email, password=body.password, full_name=body.full_name,
                                 site_code=body.site_code, ip=client_ip(request))
    return {"status": "pending", "message": "Your request was received. An administrator will approve it."}


@router.post("/trial")
def trial(request: Request, response: Response,
          db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    if not settings.trial_enabled:
        raise HTTPException(404, "not found")
    user, raw = auth_service.trial_login(db, settings, client_ip(request))
    _set_refresh_cookie(response, raw, settings)
    return _session_body(user, auth_service.access_token_for(user, settings), settings)


@router.post("/refresh")
def refresh(response: Response,
            tb_refresh: str | None = Cookie(default=None),
            db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    if not tb_refresh:
        raise HTTPException(401, "no refresh token")
    try:
        user, raw = auth_service.rotate(db, settings, tb_refresh)
    except auth_service.InvalidRefresh as exc:
        raise HTTPException(401, "refresh token invalid") from exc
    _set_refresh_cookie(response, raw, settings)
    return _session_body(user, auth_service.access_token_for(user, settings), settings)


@router.post("/logout", status_code=204)
def logout(tb_refresh: str | None = Cookie(default=None), db: Session = Depends(get_db)):
    if tb_refresh:
        auth_service.revoke(db, tb_refresh)
    response = Response(status_code=204)
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_PATH)
    return response


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return user_out(user)
