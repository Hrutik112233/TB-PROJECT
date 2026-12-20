"""Background processing of submitted encounters (SPEC §6.1, §8).

State flow:
  submitted -> processing -> complete
  submitted/queued -> queued    (ML unavailable: retry with backoff)
  any -> failed                 (retries exhausted, or ML rejected the input)
A submitted encounter whose audio turns out to be unusable goes back to draft so the
health worker can re-record (SPEC §5.1).
"""

import base64
import hashlib
import logging
import threading
import uuid
from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from .. import constants as C
from ..audit import record
from ..config import Settings
from ..db import utcnow
from ..models import Encounter, ModelVersion, Recording, Referral, Result, SymptomResponse
from ..rules import backoff_seconds, categorize
from ..symptoms import schema_for
from .ml_client import MLClient, MLRejected, MLUnavailable
from .storage import LocalObjectStore

log = logging.getLogger("tb.processing")


def check_recording_quality(db: Session, ml: MLClient, store: LocalObjectStore, rec: Recording) -> None:
    """Run the ML quality checks for one recording. Raises MLUnavailable if the service is down."""
    data = store.get(rec.object_key)
    try:
        quality = ml.quality(data, rec.original_filename or "audio.wav")
    except MLRejected as exc:  # e.g. undecodable file: a failed check, not a service error
        quality = {"passed": False, "reasons": ["UNREADABLE_AUDIO"], "detail": exc.detail}
    rec.quality = quality
    rec.quality_status = C.QUALITY_PASSED if quality["passed"] else C.QUALITY_FAILED
    db.commit()


def resolve_pending_quality(db: Session, ml: MLClient, store: LocalObjectStore, encounter_id: str) -> None:
    pending = db.scalars(
        select(Recording).where(
            Recording.encounter_id == encounter_id,
            Recording.quality_status == C.QUALITY_PENDING,
            Recording.purged_at.is_(None),
        )
    ).all()
    for rec in pending:
        check_recording_quality(db, ml, store, rec)


def passed_recordings(db: Session, encounter_id: str) -> list[Recording]:
    return list(db.scalars(
        select(Recording)
        .where(
            Recording.encounter_id == encounter_id,
            Recording.quality_status == C.QUALITY_PASSED,
            Recording.purged_at.is_(None),
        )
        .order_by(Recording.seq)
    ).all())


def _schedule_retry(enc: Encounter, settings: Settings, error: str) -> None:
    enc.attempts += 1
    enc.last_error = error[:1000]
    if enc.attempts >= settings.ml_retry_max:
        enc.status = C.FAILED
        enc.next_attempt_at = None
        log.error("encounter %s failed after %d attempts: %s", enc.id, enc.attempts, error)
    else:
        enc.status = C.QUEUED
        delay = backoff_seconds(enc.attempts, settings.ml_retry_base_s, settings.ml_retry_cap_s)
        enc.next_attempt_at = utcnow() + timedelta(seconds=delay)


def _sync_model_version(db: Session, info: dict) -> ModelVersion:
    mv = db.scalar(select(ModelVersion).where(ModelVersion.artifact_hash == info["artifact_hash"]))
    if mv is None:
        mv = ModelVersion(
            version=info["version"],
            artifact_hash=info["artifact_hash"],
            is_placeholder=info["is_placeholder"],
            config_snapshot={"thresholds": info["thresholds"], "fusion_weights": info["fusion_weights"]},
            metrics=info.get("metrics", {}),
            status="candidate",
        )
        db.add(mv)
    has_active = db.scalar(select(ModelVersion.id).where(ModelVersion.status == "active"))
    if has_active is None:
        mv.status = "active"
    db.flush()
    return mv


def _payload(db: Session, enc: Encounter, recs: list[Recording], info: dict, store: LocalObjectStore, schema: dict) -> dict:
    symptoms = db.scalar(select(SymptomResponse).where(SymptomResponse.encounter_id == enc.id))
    recordings = []
    for rec in recs:
        data = store.get(rec.object_key)
        recordings.append({
            "recording_id": rec.id,
            "sha256": hashlib.sha256(data).hexdigest(),
            "wav_base64": base64.b64encode(data).decode(),
        })
    return {
        "request_id": str(uuid.uuid4()),
        "encounter_id": enc.id,
        "model_version": info["version"],
        "recordings": recordings,
        "symptoms": {"schema_version": schema["schema_version"], "answers": symptoms.answers},
    }


def _store_result(db: Session, enc: Encounter, mv: ModelVersion, out: dict) -> None:
    thresholds = mv.config_snapshot["thresholds"]
    category, recommendation = categorize(out["risk_probability"], out["confidence_band"], thresholds)
    result = Result(
        encounter_id=enc.id,
        model_version_id=mv.id,
        risk_probability=out["risk_probability"],
        risk_score=round(out["risk_probability"] * 100),
        risk_category=category,
        confidence_band=out["confidence_band"],
        confidence_reasons=out["confidence_reasons"],
        factors=out["factors"],
        recommendation=recommendation,
        stage_timings_ms=out.get("stage_timings_ms", {}),
    )
    db.add(result)
    db.flush()

    enc.latest_result_id = result.id
    enc.status = C.COMPLETE
    enc.attempts = 0
    enc.last_error = None
    enc.next_attempt_at = None

    if recommendation == C.REC_REFER:
        _ensure_referral(db, enc, result.id)

    record(
        db,
        action="result.create",
        object_type="result",
        object_id=result.id,
        site_id=enc.site_id,
        model_version_id=mv.id,
        details={"category": category, "confidence": out["confidence_band"], "recommendation": recommendation},
    )
    db.commit()


def _ensure_referral(db: Session, enc: Encounter, result_id: str) -> None:
    referral = db.scalar(select(Referral).where(Referral.encounter_id == enc.id))
    if referral is None:
        db.add(Referral(encounter_id=enc.id, result_id=result_id, status=C.REFERRAL_RECOMMENDED))
    elif referral.status == C.REFERRAL_RECOMMENDED:
        referral.result_id = result_id


def process_encounter(db: Session, ml: MLClient, store: LocalObjectStore, settings: Settings, enc: Encounter) -> None:
    schema = schema_for(settings)
    try:
        resolve_pending_quality(db, ml, store, enc.id)
    except MLUnavailable as exc:
        _schedule_retry(enc, settings, f"quality check unavailable: {exc}")
        db.commit()
        return

    recs = passed_recordings(db, enc.id)
    if len(recs) < settings.min_usable_recordings:
        enc.status = C.DRAFT
        enc.last_error = "INSUFFICIENT_USABLE_AUDIO"
        enc.next_attempt_at = None
        db.commit()
        return

    try:
        info = ml.model_info()
    except MLUnavailable as exc:
        _schedule_retry(enc, settings, f"model info unavailable: {exc}")
        db.commit()
        return

    mv = _sync_model_version(db, info)
    payload = _payload(db, enc, recs, info, store, schema)
    enc.status = C.PROCESSING
    db.commit()

    try:
        out = ml.predict(payload)
    except MLUnavailable as exc:
        _schedule_retry(enc, settings, f"ML service unavailable: {exc}")
        db.commit()
        return
    except MLRejected as exc:
        if exc.status == 409:  # model version changed under us; retry with a fresh model info call
            _schedule_retry(enc, settings, exc.detail)
            db.commit()
            return
        enc.status = C.FAILED
        enc.last_error = f"ML rejected input: {exc.detail}"[:1000]
        enc.next_attempt_at = None
        db.commit()
        return

    _store_result(db, enc, mv, out)


def process_due(session_factory: sessionmaker, ml: MLClient, store: LocalObjectStore, settings: Settings) -> int:
    """Process every encounter whose retry time has arrived. Returns the number handled."""
    now = utcnow()
    with session_factory() as db:
        due_ids = [
            enc_id for enc_id in db.scalars(
                select(Encounter.id).where(
                    Encounter.status.in_([C.SUBMITTED, C.QUEUED]),
                    Encounter.deleted_at.is_(None),
                    or_(Encounter.next_attempt_at.is_(None), Encounter.next_attempt_at <= now),
                )
            ).all()
        ]

    for enc_id in due_ids:
        with session_factory() as db:
            enc = db.get(Encounter, enc_id)
            if enc is None:
                continue
            try:
                process_encounter(db, ml, store, settings, enc)
            except Exception as exc:  # keep the worker alive; treat unexpected errors as retryable
                log.exception("unexpected error processing encounter %s", enc_id)
                db.rollback()
                enc = db.get(Encounter, enc_id)
                _schedule_retry(enc, settings, f"unexpected error: {exc}")
                db.commit()
    return len(due_ids)


class Worker:
    """Polls for due encounters on a background thread."""

    def __init__(self, session_factory, ml: MLClient, store: LocalObjectStore, settings: Settings):
        self._args = (session_factory, ml, store, settings)
        self._interval = settings.worker_interval_s
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="tb-worker", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                process_due(*self._args)
            except Exception:
                log.exception("worker loop error")
            self._stop.wait(self._interval)
