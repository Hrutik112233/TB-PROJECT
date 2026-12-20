from datetime import date

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import constants as C
from ..deps import client_ip, get_db, get_ml, require_roles
from ..models import ModelVersion, User
from ..ports import InferenceService
from ..schemas import model_out
from ..services import reporting
from ..services.model_registry import activate

router = APIRouter(tags=["reports"])
READERS = (C.ADMIN, C.RESEARCHER)


@router.get("/dashboard")
def dashboard(
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    site_id: str | None = None,
    user: User = Depends(require_roles(*READERS)),
    db: Session = Depends(get_db),
):
    encounters = reporting.scoped_encounters(db, user, date_from, date_to, site_id)
    scope = "all_sites" if user.role == C.RESEARCHER else "site"
    return {"scope": scope, **reporting.aggregate(db, encounters)}


@router.get("/exports/aggregate.csv")
def export_aggregate(
    request: Request,
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    user: User = Depends(require_roles(*READERS)),
    db: Session = Depends(get_db),
):
    body = reporting.export_csv(db, user, date_from, date_to, client_ip(request))
    return Response(content=body, media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=aggregate.csv"})


@router.get("/audit")
def audit_log(
    before: int | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    user: User = Depends(require_roles(*READERS)),
    db: Session = Depends(get_db),
):
    rows, next_before = reporting.audit_page(db, user, before, limit)
    return {
        "items": [
            {
                "id": a.id,
                "occurred_at": a.occurred_at.isoformat(),
                "actor_id": a.actor_id,
                "actor_role": a.actor_role,
                "site_id": a.site_id,
                "action": a.action,
                "object_type": a.object_type,
                "object_id": a.object_id,
                "model_version_id": a.model_version_id,
                "request_id": a.request_id,
                "details": a.details,
            }
            for a in rows
        ],
        "next_before": next_before,
    }


@router.get("/models")
def list_models(user: User = Depends(require_roles(*READERS)), db: Session = Depends(get_db)):
    return [model_out(m) for m in db.scalars(select(ModelVersion).order_by(ModelVersion.created_at.desc())).all()]


@router.post("/models/{model_id}/activate")
def activate_model(model_id: str, request: Request, user: User = Depends(require_roles(C.ADMIN)),
                   db: Session = Depends(get_db), ml: InferenceService = Depends(get_ml)):
    return model_out(activate(db, ml, user, model_id, client_ip(request)))
