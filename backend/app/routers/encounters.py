from datetime import date

from fastapi import APIRouter, Depends, Query, Request

from .. import constants as C
from ..deps import client_ip, get_current_user, get_encounter_service, require_roles
from ..models import User
from ..schemas import (
    EncounterCreateIn,
    EncounterUpdateIn,
    SymptomsIn,
    deidentified_encounter_out,
    encounter_out,
    recording_out,
    referral_out,
    result_out,
    review_out,
)
from ..services.encounters import EncounterService

router = APIRouter(prefix="/encounters", tags=["encounters"])
ALLOWED_DETAIL = (C.HEALTH_WORKER, C.CLINICIAN, C.ADMIN)


@router.post("", status_code=201)
def create_encounter(body: EncounterCreateIn, request: Request,
                     user: User = Depends(require_roles(C.HEALTH_WORKER, C.ADMIN)),
                     svc: EncounterService = Depends(get_encounter_service)):
    enc = svc.create(user, patient_pseudo_id=body.patient_pseudo_id, age_years=body.age_years, sex=body.sex,
                     encounter_date=body.encounter_date, ip=client_ip(request))
    return encounter_out(enc)


@router.get("")
def list_encounters(
    user: User = Depends(get_current_user),
    svc: EncounterService = Depends(get_encounter_service),
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    status: str | None = None,
    risk_category: str | None = None,
    confidence_band: str | None = None,
    referral_status: str | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    cursor: str | None = None,
):
    filters = {
        "date_from": date_from, "date_to": date_to, "status": status, "risk_category": risk_category,
        "confidence_band": confidence_band, "referral_status": referral_status,
    }
    rows, next_cursor = svc.list_page(user, filters, cursor, limit)
    if user.role == C.RESEARCHER:
        items = [deidentified_encounter_out(e, r, f) for e, r, f in rows]
    else:
        items = [
            {
                **encounter_out(e),
                "risk_category": r.risk_category if r else None,
                "confidence_band": r.confidence_band if r else None,
                "referral_status": f.status if f else None,
            }
            for e, r, f in rows
        ]
    return {"items": items, "next_cursor": next_cursor}


@router.get("/{encounter_id}")
def get_encounter(encounter_id: str, user: User = Depends(get_current_user),
                  svc: EncounterService = Depends(get_encounter_service)):
    enc = svc.get_visible(user, encounter_id, allow_roles=ALLOWED_DETAIL)
    parts = svc.detail_parts(user, enc)
    out = {
        **encounter_out(enc),
        "referral": referral_out(parts["referral"]) if parts["referral"] else None,
        "review": review_out(parts["review"]) if parts["review"] else None,
    }
    if user.role == C.ADMIN:
        return out
    out["recordings"] = [recording_out(r) for r in parts["recordings"]]
    symptoms = parts["symptoms"]
    out["symptoms"] = {"answers": symptoms.answers, "complete": symptoms.complete} if symptoms else None
    out["result"] = result_out(parts["result"], parts["result_model"]) if parts["result"] else None
    return out


@router.patch("/{encounter_id}")
def update_encounter(encounter_id: str, body: EncounterUpdateIn, user: User = Depends(get_current_user),
                     svc: EncounterService = Depends(get_encounter_service)):
    enc = svc.get_visible(user, encounter_id, allow_roles=(C.HEALTH_WORKER,))
    updates = body.model_dump(exclude_unset=True, exclude_none=True)
    return encounter_out(svc.update(enc, updates))


@router.delete("/{encounter_id}", status_code=204)
def delete_encounter(encounter_id: str, request: Request, user: User = Depends(get_current_user),
                     svc: EncounterService = Depends(get_encounter_service)):
    enc = svc.get_visible(user, encounter_id, allow_roles=(C.ADMIN,))
    svc.soft_delete(user, enc, client_ip(request))


@router.get("/{encounter_id}/symptoms")
def get_symptoms(encounter_id: str, user: User = Depends(get_current_user),
                 svc: EncounterService = Depends(get_encounter_service)):
    enc = svc.get_visible(user, encounter_id, allow_roles=(C.HEALTH_WORKER, C.CLINICIAN))
    schema = svc.symptoms_schema()
    row = svc.get_symptoms(enc)
    return {
        "schema_version": schema["schema_version"],
        "fields": schema["fields"],
        "answers": row.answers if row else {},
        "complete": row.complete if row else False,
    }


@router.put("/{encounter_id}/symptoms")
def put_symptoms(encounter_id: str, body: SymptomsIn, user: User = Depends(get_current_user),
                 svc: EncounterService = Depends(get_encounter_service)):
    enc = svc.get_visible(user, encounter_id, allow_roles=(C.HEALTH_WORKER,))
    row = svc.save_symptoms(enc, body.answers)
    return {"answers": row.answers, "complete": row.complete}


@router.post("/{encounter_id}/submit")
def submit_encounter(encounter_id: str, request: Request, user: User = Depends(get_current_user),
                     svc: EncounterService = Depends(get_encounter_service)):
    enc = svc.get_visible(user, encounter_id, allow_roles=(C.HEALTH_WORKER,))
    return encounter_out(svc.submit(user, enc, client_ip(request)))
