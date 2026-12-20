"""Request dependencies: DB session, authenticated user, role and scope checks."""

from typing import Iterator

import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from . import constants as C
from .config import Settings
from .models import Encounter, User
from .security import decode_access_token
from .services.ml_client import MLClient
from .services.storage import LocalObjectStore


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Iterator[Session]:
    db = request.app.state.session_factory()
    try:
        yield db
    finally:
        db.close()


def get_ml(request: Request) -> MLClient:
    return request.app.state.ml


def get_store(request: Request) -> LocalObjectStore:
    return request.app.state.store


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User:
    header = request.headers.get("authorization", "")
    if not header.startswith("Bearer "):
        raise HTTPException(401, "missing bearer token")
    try:
        claims = decode_access_token(header[7:], secret=settings.jwt_secret, algorithm=settings.jwt_algorithm)
    except jwt.PyJWTError as exc:
        raise HTTPException(401, "invalid or expired token") from exc
    user = db.get(User, claims["sub"])
    if user is None or not user.active:
        raise HTTPException(401, "account inactive or unknown")
    return user


def require_roles(*roles: str):
    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "role not permitted for this action")
        return user

    return dependency


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def load_encounter(db: Session, user: User, encounter_id: str, *, allow_roles: tuple[str, ...] = ()) -> Encounter:
    """Fetch an encounter the user may see. Out-of-scope encounters return 404 so IDs cannot be probed.

    `allow_roles` narrows which roles may reach the encounter at all; a role that is in scope
    but not allowed gets 403.
    """
    enc = db.get(Encounter, encounter_id)
    if enc is None or enc.deleted_at is not None:
        raise HTTPException(404, "encounter not found")
    if not in_scope(user, enc):
        raise HTTPException(404, "encounter not found")
    if allow_roles and user.role not in allow_roles:
        raise HTTPException(403, "role not permitted for this action")
    return enc


def in_scope(user: User, enc: Encounter) -> bool:
    if user.role == C.HEALTH_WORKER:
        return enc.created_by == user.id and enc.site_id == user.site_id
    if user.role in (C.CLINICIAN, C.ADMIN):
        return enc.site_id == user.site_id
    return False  # researchers use the de-identified list only


def site_scope(user: User) -> str | None:
    """None means all sites (researcher); otherwise the user's own site id."""
    if user.role == C.RESEARCHER:
        return None
    return user.site_id
