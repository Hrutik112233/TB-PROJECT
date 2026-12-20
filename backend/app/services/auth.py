"""Authentication: login with lockout, self-service account requests, free trial,
refresh-token rotation and logout (SPEC §9.1, NFR-2)."""

import secrets
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import constants as C
from ..audit import record
from ..config import Settings
from ..db import as_utc, utcnow
from ..errors import Conflict, Locked, Unprocessable
from ..models import RefreshToken, Site, User
from ..security import (
    create_access_token,
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    verify_password,
)


class InvalidCredentials(Exception):
    pass


class PendingApproval(Exception):
    """Correct password, but an administrator has not activated the account yet."""


class InvalidRefresh(Exception):
    pass


def authenticate(db: Session, settings: Settings, email: str, password: str, ip: str | None) -> tuple[User, str]:
    """Return (user, raw refresh token). Raises InvalidCredentials, PendingApproval or Locked."""
    now = utcnow()
    user = db.scalar(select(User).where(User.email == email.lower()))
    if user is None:
        record(db, action="login.failure", object_type="user", ip_address=ip,
               details={"reason": "unknown_user"})
        db.commit()
        raise InvalidCredentials()

    locked_until = as_utc(user.locked_until)
    if locked_until and locked_until > now:
        raise Locked()

    if not verify_password(user.password_hash, password):
        user.failed_login_count += 1
        if user.failed_login_count >= settings.lockout_attempts:
            user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
            user.failed_login_count = 0
        record(db, action="login.failure", object_type="user", object_id=user.id, actor=user, ip_address=ip,
               details={"reason": "bad_password"})
        db.commit()
        raise InvalidCredentials()

    if not user.active:
        # Only after the password matched, so the message does not reveal which emails exist.
        record(db, action="login.failure", object_type="user", object_id=user.id, actor=user, ip_address=ip,
               details={"reason": "pending_approval"})
        db.commit()
        raise PendingApproval()

    user.failed_login_count = 0
    user.locked_until = None
    record(db, action="login.success", object_type="user", object_id=user.id, actor=user, ip_address=ip)
    refresh = issue_refresh_token(db, user, settings)
    db.commit()
    return user, refresh


def request_account(db: Session, *, email: str, password: str, full_name: str, site_code: str,
                    ip: str | None) -> User:
    """Self-service sign-up. The account is inactive until a site administrator activates it."""
    site = db.scalar(select(Site).where(Site.code == site_code, Site.active.is_(True)))
    if site is None:
        raise Unprocessable("unknown site code")
    email = email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise Conflict("an account with this email already exists")
    user = User(
        email=email,
        password_hash=hash_password(password),
        full_name=full_name,
        role=C.HEALTH_WORKER,
        site_id=site.id,
        active=False,
    )
    db.add(user)
    db.flush()
    record(db, action="user.request", object_type="user", object_id=user.id, actor=None, site_id=site.id,
           ip_address=ip, details={"site_code": site_code})
    db.commit()
    return user


def trial_login(db: Session, settings: Settings, ip: str | None) -> tuple[User, str]:
    """Create a fresh, isolated trial account and sign it in.

    Each visitor gets their own health-worker account in a sample site, so trial
    sessions never see each other's cases. The password is random and never shown.
    """
    site = db.scalar(select(Site).where(Site.code == settings.trial_site_code))
    if site is None:
        site = Site(code=settings.trial_site_code, name="Free trial (sample data)", region="demo")
        db.add(site)
        db.flush()
    user = User(
        email=f"trial-{uuid.uuid4().hex[:12]}@trial.invalid",
        password_hash=hash_password(secrets.token_urlsafe(32)),
        full_name="Trial user",
        role=C.HEALTH_WORKER,
        site_id=site.id,
    )
    db.add(user)
    db.flush()
    record(db, action="login.success", object_type="user", object_id=user.id, actor=user, ip_address=ip,
           details={"trial": True})
    refresh = issue_refresh_token(db, user, settings)
    db.commit()
    return user, refresh


def issue_refresh_token(db: Session, user: User, settings: Settings) -> str:
    raw = new_refresh_token()
    db.add(RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(raw),
        expires_at=utcnow() + timedelta(hours=settings.refresh_ttl_h),
    ))
    return raw


def rotate(db: Session, settings: Settings, raw: str) -> tuple[User, str]:
    """Single-use refresh: the presented token is revoked and a new one returned."""
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw)))
    if row is None or row.revoked_at is not None or as_utc(row.expires_at) <= utcnow():
        raise InvalidRefresh()
    user = db.get(User, row.user_id)
    if user is None or not user.active:
        raise InvalidRefresh()
    row.revoked_at = utcnow()
    new_raw = issue_refresh_token(db, user, settings)
    db.commit()
    return user, new_raw


def revoke(db: Session, raw: str) -> None:
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw)))
    if row and row.revoked_at is None:
        row.revoked_at = utcnow()
        db.commit()


def access_token_for(user: User, settings: Settings) -> str:
    return create_access_token(
        user_id=user.id,
        role=user.role,
        site_id=user.site_id,
        now=utcnow(),
        ttl_min=settings.access_ttl_min,
        secret=settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
