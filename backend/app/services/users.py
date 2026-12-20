"""Site user administration (SPEC §3, FR-2). Admins only see and manage their own site."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import constants as C
from ..audit import record
from ..errors import BadRequest, Conflict, NotFound, Unprocessable
from ..models import User
from ..security import hash_password


def list_site_users(db: Session, admin: User) -> list[User]:
    return list(db.scalars(select(User).where(User.site_id == admin.site_id).order_by(User.email)).all())


def create_user(db: Session, admin: User, *, email: str, password: str, full_name: str, role: str,
                ip: str | None) -> User:
    email = email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise Conflict("email already registered")
    # Researchers are cross-site and carry no site; everyone else belongs to the admin's site.
    site_id = None if role == C.RESEARCHER else admin.site_id
    user = User(email=email, password_hash=hash_password(password), full_name=full_name, role=role,
                site_id=site_id)
    db.add(user)
    db.flush()
    record(db, action="user.create", object_type="user", object_id=user.id, actor=admin, ip_address=ip,
           details={"role": role})
    db.commit()
    return user


def update_user(db: Session, admin: User, user_id: str, *, role: str | None, active: bool | None,
                ip: str | None) -> User:
    target = db.get(User, user_id)
    if target is None or target.site_id != admin.site_id or target.role == C.RESEARCHER:
        raise NotFound("user not found")  # outside the admin's site is invisible
    if target.id == admin.id and active is False:
        raise BadRequest("admins cannot deactivate their own account")

    changes: dict = {}
    if role is not None and role != target.role:
        if role == C.RESEARCHER:
            raise Unprocessable("researcher accounts are created separately")
        target.role = role
        changes["role"] = role
    if active is not None and active != target.active:
        target.active = active
        changes["active"] = active
    if changes:
        record(db, action="user.update", object_type="user", object_id=target.id, actor=admin, ip_address=ip,
               details=changes)
    db.commit()
    return target
