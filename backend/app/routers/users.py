from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import constants as C
from ..audit import record
from ..deps import client_ip, get_db, require_roles
from ..models import User
from ..schemas import UserCreateIn, UserUpdateIn, user_out
from ..security import hash_password

router = APIRouter(prefix="/users", tags=["users"])


def _admin_site_user(db: Session, admin: User, user_id: str) -> User:
    """Users outside the admin's site are invisible (404)."""
    target = db.get(User, user_id)
    if target is None or target.site_id != admin.site_id or target.role == C.RESEARCHER:
        raise HTTPException(404, "user not found")
    return target


@router.get("")
def list_users(admin: User = Depends(require_roles(C.ADMIN)), db: Session = Depends(get_db)):
    users = db.scalars(select(User).where(User.site_id == admin.site_id).order_by(User.email)).all()
    return [user_out(u) for u in users]


@router.post("", status_code=201)
def create_user(body: UserCreateIn, request: Request,
                admin: User = Depends(require_roles(C.ADMIN)), db: Session = Depends(get_db)):
    if db.scalar(select(User.id).where(User.email == body.email.lower())):
        raise HTTPException(409, "email already registered")
    # Researchers are cross-site and carry no site; everyone else belongs to the admin's site.
    site_id = None if body.role == C.RESEARCHER else admin.site_id
    user = User(
        email=body.email.lower(),
        password_hash=hash_password(body.password),
        full_name=body.full_name,
        role=body.role,
        site_id=site_id,
    )
    db.add(user)
    db.flush()
    record(db, action="user.create", object_type="user", object_id=user.id, actor=admin,
           ip_address=client_ip(request), details={"role": user.role})
    db.commit()
    return user_out(user)


@router.patch("/{user_id}")
def update_user(user_id: str, body: UserUpdateIn, request: Request,
                admin: User = Depends(require_roles(C.ADMIN)), db: Session = Depends(get_db)):
    target = _admin_site_user(db, admin, user_id)
    if target.id == admin.id and body.active is False:
        raise HTTPException(400, "admins cannot deactivate their own account")
    changes = {}
    if body.role is not None and body.role != target.role:
        if body.role == C.RESEARCHER:
            raise HTTPException(400, "researcher accounts are created separately")
        target.role = body.role
        changes["role"] = body.role
    if body.active is not None and body.active != target.active:
        target.active = body.active
        changes["active"] = body.active
    if changes:
        record(db, action="user.update", object_type="user", object_id=target.id, actor=admin,
               ip_address=client_ip(request), details=changes)
    db.commit()
    return user_out(target)
