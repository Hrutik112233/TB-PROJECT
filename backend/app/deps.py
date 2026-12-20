"""Request dependencies: DB session, configuration, authenticated user, role checks and
service providers. Routers receive collaborators from here instead of building them."""

from typing import Iterator

import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .config import Settings
from .models import User
from .ports import InferenceService, ObjectStore
from .security import decode_access_token
from .services.encounters import EncounterService
from .services.recordings import RecordingService


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Iterator[Session]:
    db = request.app.state.session_factory()
    try:
        yield db
    finally:
        db.close()


def get_ml(request: Request) -> InferenceService:
    return request.app.state.ml


def get_store(request: Request) -> ObjectStore:
    return request.app.state.store


def get_encounter_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    ml: InferenceService = Depends(get_ml),
    store: ObjectStore = Depends(get_store),
) -> EncounterService:
    return EncounterService(db, settings, ml, store)


def get_recording_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    ml: InferenceService = Depends(get_ml),
    store: ObjectStore = Depends(get_store),
) -> RecordingService:
    return RecordingService(db, settings, ml, store)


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
