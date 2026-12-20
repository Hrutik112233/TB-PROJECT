from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from .. import constants as C
from ..deps import client_ip, get_db, require_roles
from ..models import User
from ..schemas import UserCreateIn, UserUpdateIn, user_out
from ..services import users as user_service

router = APIRouter(prefix="/users", tags=["users"])


@router.get("")
def list_users(admin: User = Depends(require_roles(C.ADMIN)), db: Session = Depends(get_db)):
    return [user_out(u) for u in user_service.list_site_users(db, admin)]


@router.post("", status_code=201)
def create_user(body: UserCreateIn, request: Request,
                admin: User = Depends(require_roles(C.ADMIN)), db: Session = Depends(get_db)):
    user = user_service.create_user(db, admin, email=body.email, password=body.password,
                                    full_name=body.full_name, role=body.role, ip=client_ip(request))
    return user_out(user)


@router.patch("/{user_id}")
def update_user(user_id: str, body: UserUpdateIn, request: Request,
                admin: User = Depends(require_roles(C.ADMIN)), db: Session = Depends(get_db)):
    user = user_service.update_user(db, admin, user_id, role=body.role, active=body.active, ip=client_ip(request))
    return user_out(user)
