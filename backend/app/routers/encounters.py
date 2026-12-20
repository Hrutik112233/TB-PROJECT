import base64
import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from .. import constants as C
from .. import symptoms as sym
from ..audit import record
from ..config import Settings
from ..db import utcnow
from ..deps import client_ip, get_current_user, get_db, get_ml, get_settings, get_store, load_encounter
from ..models import Encounter, ModelVersion, Recording, Referral, Result, Review, Site, SymptomResponse, User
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
from ..services.ml_client import MLClient, MLUnavailable
from ..services.processing import passed_recordings, resolve_pending_quality
from ..services.storage import LocalObjectStore

router = APIRouter(prefix="/encounters", tags=["encounters"])

DEFAULT_PATIENT_ID_PATTERN = r"[A-Za-z0-9-]{4,64}"


def _check_patient_id(db: Session, site_id: str, patient_id: str) -> None:
    site = db.get(Site, site_id)
    pattern = (site.patient_id_pattern if site and site.patient_id_pattern else DEFAULT_PATIENT_ID_PATTERN)
    if not re.fullmatch(pattern, patient_id):
        raise HTTPException(422, "patient ID does not match this site's format")


def _encode_cursor(enc: Encounter) -> str:
    return base64.urlsafe_b64encode(f"{enc.encounter_date.isoformat()}|{enc.id}".encode()).decode()


def _decode_cursor(cursor: str) -> tuple[date, str]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode()).decode()
        d, enc_id = raw.split("|", 1)
        return date.fromisoformat(d), enc_id
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(400, "invalid cursor") from exc


@router.post("", status_code=201)
def create_encounter(body: EncounterCreateIn, request: Request,
                     user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role not in (C.HEALTH_WORKER, C.ADMIN):
        raise HTTPException(403, "role not permitted for this action")
    _check_patient_id(db, user.site_id, body.patient_pseudo_id)
    enc = Encounter(
        site_id=user.site_id,
        created_by=user.id,
        patient_pseudo_id=body.patient_pseudo_id,
        age_years=body.age_years,
        sex=body.sex,
        encounter_date=body.encounter_date or utcnow().date(),
        status=C.DRAFT,
    )
    db.add(enc)
    db.flush()
    db.add(SymptomResponse(encounter_id=enc.id, schema_version=sym.schema_for(request.app.state.settings)["schema_version"],
                           answers={}, complete=False))
    record(db, action="encounter.create", object_type="encounter", object_id=enc.id, actor=user,
           ip_address=client_ip(request))
    db.commit()
    return encounter_out(enc)


@router.get("")
def list_encounters(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    status: str | None = None,
    risk_category: str | None = None,
    confidence_band: str | None = None,
    referral_status: str | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    cursor: str | None = None,
):
    stmt = (
        select(Encounter, Result, Referral)
        .outerjoin(Result, Result.id == Encounter.latest_result_id)
        .outerjoin(Referral, Referral.encounter_id == Encounter.id)
        .where(Encounter.deleted_at.is_(None))
    )
    if user.role == C.HEALTH_WORKER:
        stmt = stmt.where(Encounter.created_by == user.id, Encounter.site_id == user.site_id)
    elif user.role in (C.CLINICIAN, C.ADMIN):
        stmt = stmt.where(Encounter.site_id == user.site_id)
    elif user.role != C.RESEARCHER:
        raise HTTPException(403, "role not permitted")

    if date_from:
        stmt = stmt.where(Encounter.encounter_date >= date_from)
    if date_to:
        stmt = stmt.where(Encounter.encounter_date <= date_to)
    if status:
        stmt = stmt.where(Encounter.status == status)
    if risk_category:
        stmt = stmt.where(Result.risk_category == risk_category)
    if confidence_band:
        stmt = stmt.where(Result.confidence_band == confidence_band)
    if referral_status:
        stmt = stmt.where(Referral.status == referral_status)

    if cursor:
        cur_date, cur_id = _decode_cursor(cursor)
        stmt = stmt.where(or_(
            Encounter.encounter_date < cur_date,
            and_(Encounter.encounter_date == cur_date, Encounter.id < cur_id),
        ))

    rows = db.execute(
        stmt.order_by(Encounter.encounter_date.desc(), Encounter.id.desc()).limit(limit + 1)
    ).all()
    page, more = rows[:limit], len(rows) > limit

    if user.role == C.RESEARCHER:
        items = [deidentified_encounter_out(e, r, f) for e, r, f in page]
    else:
        items = [
            {
                **encounter_out(e),
                "risk_category": r.risk_category if r else None,
                "confidence_band": r.confidence_band if r else None,
                "referral_status": f.status if f else None,
            }
            for e, r, f in page
        ]
    next_cursor = _encode_cursor(page[-1][0]) if more and page else None
    return {"items": items, "next_cursor": next_cursor}


@router.get("/{encounter_id}")
def get_encounter(encounter_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    enc = load_encounter(db, user, encounter_id, allow_roles=(C.HEALTH_WORKER, C.CLINICIAN, C.ADMIN))
    out = {**encounter_out(enc), "referral": None, "review": None}

    referral = db.scalar(select(Referral).where(Referral.encounter_id == enc.id))
    out["referral"] = referral_out(referral) if referral else None

    if user.role == C.ADMIN:  # metadata only (SPEC §3)
        return out

    recs = db.scalars(select(Recording).where(Recording.encounter_id == enc.id).order_by(Recording.seq)).all()
    symptoms = db.scalar(select(SymptomResponse).where(SymptomResponse.encounter_id == enc.id))
    out["recordings"] = [recording_out(r) for r in recs]
    out["symptoms"] = {"answers": symptoms.answers, "complete": symptoms.complete} if symptoms else None

    if enc.latest_result_id:
        result = db.get(Result, enc.latest_result_id)
        mv = db.get(ModelVersion, result.model_version_id)
        out["result"] = result_out(result, mv)
    else:
        out["result"] = None

    review = db.scalar(select(Review).where(Review.encounter_id == enc.id).order_by(Review.created_at.desc()))
    out["review"] = review_out(review) if review else None
    return out


@router.patch("/{encounter_id}")
def update_encounter(encounter_id: str, body: EncounterUpdateIn, request: Request,
                     user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    enc = load_encounter(db, user, encounter_id, allow_roles=(C.HEALTH_WORKER,))
    if enc.status != C.DRAFT:
        raise HTTPException(409, "encounter is locked after submission")
    updates = body.model_dump(exclude_unset=True, exclude_none=True)
    if "patient_pseudo_id" in updates:
        _check_patient_id(db, enc.site_id, updates["patient_pseudo_id"])
    for key, value in updates.items():
        setattr(enc, key, value)
    db.commit()
    return encounter_out(enc)


@router.delete("/{encounter_id}", status_code=204)
def delete_encounter(encounter_id: str, request: Request,
                     user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    enc = load_encounter(db, user, encounter_id, allow_roles=(C.ADMIN,))
    enc.deleted_at = utcnow()
    record(db, action="encounter.delete", object_type="encounter", object_id=enc.id, actor=user,
           ip_address=client_ip(request))
    db.commit()


@router.get("/{encounter_id}/symptoms")
def get_symptoms(encounter_id: str, request: Request,
                 user: User = Depends(get_current_user), db: Session = Depends(get_db),
                 settings: Settings = Depends(get_settings)):
    enc = load_encounter(db, user, encounter_id, allow_roles=(C.HEALTH_WORKER, C.CLINICIAN))
    symptoms = db.scalar(select(SymptomResponse).where(SymptomResponse.encounter_id == enc.id))
    schema = sym.schema_for(settings)
    return {
        "schema_version": schema["schema_version"],
        "fields": schema["fields"],
        "answers": symptoms.answers if symptoms else {},
        "complete": symptoms.complete if symptoms else False,
    }


@router.put("/{encounter_id}/symptoms")
def put_symptoms(encounter_id: str, body: SymptomsIn,
                 user: User = Depends(get_current_user), db: Session = Depends(get_db),
                 settings: Settings = Depends(get_settings)):
    enc = load_encounter(db, user, encounter_id, allow_roles=(C.HEALTH_WORKER,))
    if enc.status != C.DRAFT:
        raise HTTPException(409, "encounter is locked after submission")
    schema = sym.schema_for(settings)
    try:
        sym.validate(body.answers, schema)
    except sym.SymptomError as exc:
        raise HTTPException(422, str(exc)) from exc

    symptoms = db.scalar(select(SymptomResponse).where(SymptomResponse.encounter_id == enc.id))
    if symptoms is None:
        symptoms = SymptomResponse(encounter_id=enc.id, schema_version=schema["schema_version"])
        db.add(symptoms)
    symptoms.answers = body.answers
    symptoms.schema_version = schema["schema_version"]
    symptoms.complete = sym.is_complete(body.answers, schema)
    db.commit()
    return {"answers": symptoms.answers, "complete": symptoms.complete}


@router.post("/{encounter_id}/submit")
def submit_encounter(encounter_id: str, request: Request,
                     user: User = Depends(get_current_user), db: Session = Depends(get_db),
                     settings: Settings = Depends(get_settings),
                     ml: MLClient = Depends(get_ml), store: LocalObjectStore = Depends(get_store)):
    enc = load_encounter(db, user, encounter_id, allow_roles=(C.HEALTH_WORKER,))
    if enc.status != C.DRAFT:
        raise HTTPException(409, "encounter already submitted")

    symptoms = db.scalar(select(SymptomResponse).where(SymptomResponse.encounter_id == enc.id))
    if symptoms is None or not symptoms.complete:
        raise HTTPException(422, "symptom questionnaire is incomplete")

    recs = db.scalars(select(Recording).where(Recording.encounter_id == enc.id, Recording.purged_at.is_(None))).all()
    if len(recs) < settings.min_usable_recordings:
        raise HTTPException(422, f"at least {settings.min_usable_recordings} recordings are required")

    try:
        resolve_pending_quality(db, ml, store, enc.id)  # best effort; the worker finishes it if ML is down
    except MLUnavailable:
        pass

    recs = db.scalars(select(Recording).where(Recording.encounter_id == enc.id, Recording.purged_at.is_(None))).all()
    pending = [r for r in recs if r.quality_status == C.QUALITY_PENDING]
    usable = passed_recordings(db, enc.id)
    if not pending and len(usable) < settings.min_usable_recordings:
        raise HTTPException(422, {
            "title": "insufficient usable audio",
            "code": "INSUFFICIENT_USABLE_AUDIO",
            "usable": len(usable),
            "required": settings.min_usable_recordings,
            "recordings": [recording_out(r) for r in recs],
        })

    enc.status = C.SUBMITTED
    enc.submitted_at = utcnow()
    enc.attempts = 0
    enc.last_error = None
    enc.next_attempt_at = None
    record(db, action="encounter.submit", object_type="encounter", object_id=enc.id, actor=user,
           ip_address=client_ip(request), details={"recordings": len(recs), "pending_quality": len(pending)})
    db.commit()
    return encounter_out(enc)
