import csv
import io
import statistics
from collections import defaultdict
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import constants as C
from ..audit import record
from ..db import as_utc
from ..deps import client_ip, get_current_user, get_db, get_ml, require_roles, site_scope
from ..models import AuditLog, Encounter, ModelVersion, Referral, Result, Site, User
from ..schemas import model_out
from ..services.ml_client import MLClient, MLUnavailable

router = APIRouter(tags=["reports"])


def _scoped_encounters(db: Session, user: User, date_from: date | None, date_to: date | None,
                       site_id: str | None = None) -> list[Encounter]:
    stmt = select(Encounter).where(Encounter.deleted_at.is_(None))
    scope = site_scope(user)
    if scope is not None:
        stmt = stmt.where(Encounter.site_id == scope)
    elif site_id:
        stmt = stmt.where(Encounter.site_id == site_id)
    if date_from:
        stmt = stmt.where(Encounter.encounter_date >= date_from)
    if date_to:
        stmt = stmt.where(Encounter.encounter_date <= date_to)
    return list(db.scalars(stmt).all())


def _aggregate(db: Session, encounters: list[Encounter]) -> dict:
    """SPEC §9.3 metrics. No patient or encounter identifiers leave this function."""
    complete = [e for e in encounters if e.status == C.COMPLETE]
    result_ids = [e.latest_result_id for e in complete if e.latest_result_id]
    results = {r.id: r for r in db.scalars(select(Result).where(Result.id.in_(result_ids))).all()} if result_ids else {}

    categories: dict[str, int] = defaultdict(int)
    durations = []
    for e in complete:
        r = results.get(e.latest_result_id)
        if r is None:
            continue
        categories[r.risk_category] += 1
        if e.submitted_at:
            durations.append((as_utc(r.created_at) - as_utc(e.submitted_at)).total_seconds())

    enc_ids = [e.id for e in encounters]
    referrals = list(db.scalars(select(Referral).where(Referral.encounter_id.in_(enc_ids))).all()) if enc_ids else []
    referred = [r for r in referrals if r.status in (C.REFERRAL_REFERRED, C.REFERRAL_COMPLETED)]
    completed = [r for r in referrals if r.status == C.REFERRAL_COMPLETED]

    def ratio(a: int, b: int) -> float | None:
        return round(a / b, 4) if b else None

    durations.sort()
    p95 = durations[min(len(durations) - 1, int(0.95 * len(durations)))] if durations else None
    return {
        "encounters_created": len(encounters),
        "encounters_submitted": sum(1 for e in encounters if e.status != C.DRAFT),
        "encounters_complete": len(complete),
        "encounters_failed": sum(1 for e in encounters if e.status == C.FAILED),
        "risk_categories": dict(categories),
        "flagged_uncertain_rate": ratio(categories.get(C.RISK_UNCERTAIN, 0), len(complete)),
        "referral_rate": ratio(len(referred), len(complete)),
        "referral_completion_rate": ratio(len(completed), len(referred)),
        "median_seconds_to_result": round(statistics.median(durations), 1) if durations else None,
        "p95_seconds_to_result": round(p95, 1) if p95 is not None else None,
        "active_health_workers": len({e.created_by for e in encounters}),
    }


@router.get("/dashboard")
def dashboard(
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    site_id: str | None = None,
    user: User = Depends(require_roles(C.ADMIN, C.RESEARCHER)),
    db: Session = Depends(get_db),
):
    encounters = _scoped_encounters(db, user, date_from, date_to, site_id)
    return {"scope": "all_sites" if site_scope(user) is None else "site", **_aggregate(db, encounters)}


@router.get("/exports/aggregate.csv")
def export_aggregate(
    request: Request,
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    user: User = Depends(require_roles(C.ADMIN, C.RESEARCHER)),
    db: Session = Depends(get_db),
):
    encounters = _scoped_encounters(db, user, date_from, date_to)
    by_site: dict[str, list[Encounter]] = defaultdict(list)
    for e in encounters:
        by_site[e.site_id].append(e)

    columns = ["site_code", "from", "to", "encounters_created", "encounters_submitted", "encounters_complete",
               "encounters_failed", "flagged_uncertain_rate", "referral_rate", "referral_completion_rate"]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=columns)
    writer.writeheader()
    for site_id, rows in sorted(by_site.items()):
        site = db.get(Site, site_id)
        agg = _aggregate(db, rows)
        writer.writerow({
            "site_code": site.code if site else "",
            "from": date_from.isoformat() if date_from else "",
            "to": date_to.isoformat() if date_to else "",
            **{k: agg[k] for k in columns[3:]},
        })

    record(db, action="export.create", object_type="export", actor=user, ip_address=client_ip(request),
           details={"rows": len(by_site), "from": date_from.isoformat() if date_from else None,
                    "to": date_to.isoformat() if date_to else None})
    db.commit()
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=aggregate.csv"},
    )


@router.get("/audit")
def audit_log(
    before: int | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    user: User = Depends(require_roles(C.ADMIN, C.RESEARCHER)),
    db: Session = Depends(get_db),
):
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    scope = site_scope(user)
    if scope is not None:
        stmt = stmt.where(AuditLog.site_id == scope)
    if before is not None:
        stmt = stmt.where(AuditLog.id < before)
    rows = db.scalars(stmt).all()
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
        "next_before": rows[-1].id if len(rows) == limit else None,
    }


@router.get("/models")
def list_models(user: User = Depends(require_roles(C.ADMIN, C.RESEARCHER)), db: Session = Depends(get_db)):
    return [model_out(m) for m in db.scalars(select(ModelVersion).order_by(ModelVersion.created_at.desc())).all()]


@router.post("/models/{model_id}/activate")
def activate_model(model_id: str, request: Request,
                   user: User = Depends(require_roles(C.ADMIN)),
                   db: Session = Depends(get_db), ml: MLClient = Depends(get_ml)):
    target = db.get(ModelVersion, model_id)
    if target is None:
        raise HTTPException(404, "model version not found")
    try:
        loaded = ml.model_info()
    except MLUnavailable as exc:
        raise HTTPException(503, "ML service unavailable") from exc
    if loaded["artifact_hash"] != target.artifact_hash:
        # Activation records intent; the ML service must actually serve this artifact.
        raise HTTPException(409, "ML service has a different model loaded; deploy this artifact first")

    for mv in db.scalars(select(ModelVersion)).all():
        mv.status = "active" if mv.id == target.id else ("retired" if mv.status == "active" else mv.status)
    record(db, action="model.activate", object_type="model_version", object_id=target.id, actor=user,
           ip_address=client_ip(request), model_version_id=target.id, details={"version": target.version})
    db.commit()
    return model_out(target)
