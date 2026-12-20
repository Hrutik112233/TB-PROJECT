"""Encounter lifecycle: create, edit, questionnaire, submission, listing and detail (SPEC §6.1, §7.1)."""

import base64
import re
from datetime import date

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from .. import constants as C
from .. import symptoms as sym
from ..audit import record
from ..config import Settings
from ..db import utcnow
from ..errors import Conflict, Forbidden, Unprocessable
from ..models import Encounter, ModelVersion, Recording, Referral, Result, Review, Site, SymptomResponse, User
from ..ports import InferenceService, ObjectStore
from .access import load_encounter
from .ml_client import MLUnavailable
from .processing import passed_recordings, resolve_pending_quality

DEFAULT_PATIENT_ID_PATTERN = r"[A-Za-z0-9-]{4,64}"


class EncounterService:
    def __init__(self, db: Session, settings: Settings, ml: InferenceService, store: ObjectStore):
        self.db = db
        self.settings = settings
        self.ml = ml
        self.store = store

    # ---- reads -------------------------------------------------------------

    def get_visible(self, user: User, encounter_id: str, allow_roles: tuple[str, ...] = ()) -> Encounter:
        return load_encounter(self.db, user, encounter_id, allow_roles=allow_roles)

    def list_page(self, user: User, filters: dict, cursor: str | None, limit: int):
        """Keyset-paginated list scoped to the user. Returns (rows, next_cursor)."""
        stmt = (
            select(Encounter, Result, Referral)
            .outerjoin(Result, Result.id == Encounter.latest_result_id)
            .outerjoin(Referral, Referral.encounter_id == Encounter.id)
            .where(Encounter.deleted_at.is_(None))
        )
        stmt = _apply_scope(stmt, user)
        stmt = _apply_filters(stmt, filters)
        if cursor:
            cur_date, cur_id = decode_cursor(cursor)
            stmt = stmt.where(or_(
                Encounter.encounter_date < cur_date,
                and_(Encounter.encounter_date == cur_date, Encounter.id < cur_id),
            ))
        rows = self.db.execute(
            stmt.order_by(Encounter.encounter_date.desc(), Encounter.id.desc()).limit(limit + 1)
        ).all()
        page = rows[:limit]
        next_cursor = encode_cursor(page[-1][0]) if len(rows) > limit and page else None
        return page, next_cursor

    def detail_parts(self, user: User, enc: Encounter) -> dict:
        """The pieces of an encounter detail that this role may see (SPEC §3)."""
        parts: dict = {
            "referral": self.db.scalar(select(Referral).where(Referral.encounter_id == enc.id)),
            "review": self.latest_review(enc),
            "recordings": [],
            "symptoms": None,
            "result": None,
            "result_model": None,
        }
        if user.role == C.ADMIN:  # metadata and referral status only
            return parts
        parts["recordings"] = list(self.db.scalars(
            select(Recording).where(Recording.encounter_id == enc.id).order_by(Recording.seq)).all())
        parts["symptoms"] = self.get_symptoms(enc)
        if enc.latest_result_id:
            result = self.db.get(Result, enc.latest_result_id)
            parts["result"] = result
            parts["result_model"] = self.db.get(ModelVersion, result.model_version_id)
        return parts

    def latest_review(self, enc: Encounter) -> Review | None:
        return self.db.scalar(
            select(Review).where(Review.encounter_id == enc.id).order_by(Review.created_at.desc()))

    def symptoms_schema(self) -> dict:
        return sym.schema_for(self.settings)

    def get_symptoms(self, enc: Encounter) -> SymptomResponse | None:
        return self.db.scalar(select(SymptomResponse).where(SymptomResponse.encounter_id == enc.id))

    # ---- writes ------------------------------------------------------------

    def create(self, user: User, *, patient_pseudo_id: str, age_years: int, sex: str,
               encounter_date: date | None, ip: str | None) -> Encounter:
        self._check_patient_id(user.site_id, patient_pseudo_id)
        enc = Encounter(
            site_id=user.site_id,
            created_by=user.id,
            patient_pseudo_id=patient_pseudo_id,
            age_years=age_years,
            sex=sex,
            encounter_date=encounter_date or utcnow().date(),
            status=C.DRAFT,
        )
        self.db.add(enc)
        self.db.flush()
        self.db.add(SymptomResponse(
            encounter_id=enc.id,
            schema_version=self.symptoms_schema()["schema_version"],
            answers={},
            complete=False,
        ))
        record(self.db, action="encounter.create", object_type="encounter", object_id=enc.id, actor=user,
               ip_address=ip)
        self.db.commit()
        return enc

    def update(self, enc: Encounter, updates: dict) -> Encounter:
        self._require_draft(enc)
        if "patient_pseudo_id" in updates:
            self._check_patient_id(enc.site_id, updates["patient_pseudo_id"])
        for key, value in updates.items():
            setattr(enc, key, value)
        self.db.commit()
        return enc

    def soft_delete(self, user: User, enc: Encounter, ip: str | None) -> None:
        enc.deleted_at = utcnow()
        record(self.db, action="encounter.delete", object_type="encounter", object_id=enc.id, actor=user,
               ip_address=ip)
        self.db.commit()

    def save_symptoms(self, enc: Encounter, answers: dict) -> SymptomResponse:
        self._require_draft(enc)
        schema = self.symptoms_schema()
        try:
            sym.validate(answers, schema)
        except sym.SymptomError as exc:
            raise Unprocessable(str(exc)) from exc

        row = self.get_symptoms(enc)
        if row is None:
            row = SymptomResponse(encounter_id=enc.id, schema_version=schema["schema_version"])
            self.db.add(row)
        row.answers = answers
        row.schema_version = schema["schema_version"]
        row.complete = sym.is_complete(answers, schema)
        self.db.commit()
        return row

    def submit(self, user: User, enc: Encounter, ip: str | None) -> Encounter:
        if enc.status != C.DRAFT:
            raise Conflict("encounter already submitted")
        symptoms = self.get_symptoms(enc)
        if symptoms is None or not symptoms.complete:
            raise Unprocessable("symptom questionnaire is incomplete")

        minimum = self.settings.min_usable_recordings
        if len(self._active_recordings(enc.id)) < minimum:
            raise Unprocessable(f"at least {minimum} recordings are required")

        try:
            resolve_pending_quality(self.db, self.ml, self.store, enc.id)  # worker finishes it if ML is down
        except MLUnavailable:
            pass

        recs = self._active_recordings(enc.id)
        pending = [r for r in recs if r.quality_status == C.QUALITY_PENDING]
        usable = passed_recordings(self.db, enc.id)
        if not pending and len(usable) < minimum:
            raise Unprocessable({
                "title": "insufficient usable audio",
                "code": "INSUFFICIENT_USABLE_AUDIO",
                "usable": len(usable),
                "required": minimum,
            })

        enc.status = C.SUBMITTED
        enc.submitted_at = utcnow()
        enc.attempts = 0
        enc.last_error = None
        enc.next_attempt_at = None
        record(self.db, action="encounter.submit", object_type="encounter", object_id=enc.id, actor=user,
               ip_address=ip, details={"recordings": len(recs), "pending_quality": len(pending)})
        self.db.commit()
        return enc

    # ---- helpers -----------------------------------------------------------

    def _active_recordings(self, encounter_id: str) -> list[Recording]:
        return list(self.db.scalars(select(Recording).where(
            Recording.encounter_id == encounter_id, Recording.purged_at.is_(None))).all())

    def _require_draft(self, enc: Encounter) -> None:
        if enc.status != C.DRAFT:
            raise Conflict("encounter is locked after submission")

    def _check_patient_id(self, site_id: str, patient_id: str) -> None:
        site = self.db.get(Site, site_id)
        pattern = site.patient_id_pattern if site and site.patient_id_pattern else DEFAULT_PATIENT_ID_PATTERN
        if not re.fullmatch(pattern, patient_id):
            raise Unprocessable("patient ID does not match this site's format")


# ---- list helpers ----------------------------------------------------------------

def _apply_scope(stmt, user: User):
    if user.role == C.HEALTH_WORKER:
        return stmt.where(Encounter.created_by == user.id, Encounter.site_id == user.site_id)
    if user.role in (C.CLINICIAN, C.ADMIN):
        return stmt.where(Encounter.site_id == user.site_id)
    if user.role == C.RESEARCHER:
        return stmt
    raise Forbidden("role not permitted")


def _apply_filters(stmt, f: dict):
    if f.get("date_from"):
        stmt = stmt.where(Encounter.encounter_date >= f["date_from"])
    if f.get("date_to"):
        stmt = stmt.where(Encounter.encounter_date <= f["date_to"])
    if f.get("status"):
        stmt = stmt.where(Encounter.status == f["status"])
    if f.get("risk_category"):
        stmt = stmt.where(Result.risk_category == f["risk_category"])
    if f.get("confidence_band"):
        stmt = stmt.where(Result.confidence_band == f["confidence_band"])
    if f.get("referral_status"):
        stmt = stmt.where(Referral.status == f["referral_status"])
    return stmt


def encode_cursor(enc: Encounter) -> str:
    return base64.urlsafe_b64encode(f"{enc.encounter_date.isoformat()}|{enc.id}".encode()).decode()


def decode_cursor(cursor: str) -> tuple[date, str]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode()).decode()
        d, enc_id = raw.split("|", 1)
        return date.fromisoformat(d), enc_id
    except (ValueError, UnicodeDecodeError) as exc:
        raise Unprocessable("invalid cursor") from exc
