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
from ..config import Settings
from ..db import utcnow
from ..models import Encounter, Recording, SymptomResponse
from ..ports import InferenceService, ObjectStore
from ..rules import backoff_seconds
from .ml_client import MLRejected, MLUnavailable
from .model_registry import sync_model_version
from .results import store_result

log = logging.getLogger("tb.processing")


# ---- recording quality ------------------------------------------------------

def check_recording_quality(db: Session, ml: InferenceService, store: ObjectStore, rec: Recording) -> None:
    """Run the ML quality checks for one recording. Raises MLUnavailable if the service is down."""
    data = store.get(rec.object_key)
    try:
        quality = ml.quality(data, rec.original_filename or "audio.wav")
    except MLRejected as exc:  # e.g. undecodable file: a failed check, not a service error
        quality = {"passed": False, "reasons": ["UNREADABLE_AUDIO"], "detail": exc.detail}
    rec.quality = quality
    rec.quality_status = C.QUALITY_PASSED if quality["passed"] else C.QUALITY_FAILED
    db.commit()


def resolve_pending_quality(db: Session, ml: InferenceService, store: ObjectStore, encounter_id: str) -> None:
    pending = db.scalars(select(Recording).where(
        Recording.encounter_id == encounter_id,
        Recording.quality_status == C.QUALITY_PENDING,
        Recording.purged_at.is_(None),
    )).all()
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


# ---- request building ---------------------------------------------------------

def build_payload(db: Session, enc: Encounter, recs: list[Recording], info: dict, store: ObjectStore) -> dict:
    """The request body the ML service expects (SPEC §8.1)."""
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
        "symptoms": {"schema_version": symptoms.schema_version, "answers": symptoms.answers},
    }


# ---- state transitions --------------------------------------------------------

def schedule_retry(enc: Encounter, settings: Settings, error: str) -> None:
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


def _fail(enc: Encounter, message: str) -> None:
    enc.status = C.FAILED
    enc.last_error = message[:1000]
    enc.next_attempt_at = None


def process_encounter(db: Session, ml: InferenceService, store: ObjectStore, settings: Settings, enc: Encounter) -> None:
    """Advance one encounter by one attempt. Commits before returning."""
    try:
        resolve_pending_quality(db, ml, store, enc.id)
    except MLUnavailable as exc:
        schedule_retry(enc, settings, f"quality check unavailable: {exc}")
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
        schedule_retry(enc, settings, f"model info unavailable: {exc}")
        db.commit()
        return

    mv = sync_model_version(db, info)
    payload = build_payload(db, enc, recs, info, store)
    enc.status = C.PROCESSING
    db.commit()

    try:
        out = ml.predict(payload)
    except MLUnavailable as exc:
        schedule_retry(enc, settings, f"ML service unavailable: {exc}")
        db.commit()
        return
    except MLRejected as exc:
        if exc.status == 409:  # model version changed under us; retry with fresh model info
            schedule_retry(enc, settings, exc.detail)
        else:
            _fail(enc, f"ML rejected input: {exc.detail}")
        db.commit()
        return

    store_result(db, enc, mv, out)
    db.commit()


def process_due(session_factory: sessionmaker, ml: InferenceService, store: ObjectStore, settings: Settings) -> int:
    """Process every encounter whose retry time has arrived. Returns the number handled."""
    now = utcnow()
    with session_factory() as db:
        due_ids = list(db.scalars(
            select(Encounter.id).where(
                Encounter.status.in_([C.SUBMITTED, C.QUEUED]),
                Encounter.deleted_at.is_(None),
                or_(Encounter.next_attempt_at.is_(None), Encounter.next_attempt_at <= now),
            )
        ).all())

    for enc_id in due_ids:
        with session_factory() as db:
            enc = db.get(Encounter, enc_id)
            if enc is None:
                continue
            try:
                process_encounter(db, ml, store, settings, enc)
            except Exception as exc:  # keep the worker alive; unexpected errors are retryable
                log.exception("unexpected error processing encounter %s", enc_id)
                db.rollback()
                enc = db.get(Encounter, enc_id)
                schedule_retry(enc, settings, f"unexpected error: {exc}")
                db.commit()
    return len(due_ids)


class Worker:
    """Polls for due encounters on a background thread."""

    def __init__(self, session_factory: sessionmaker, ml: InferenceService, store: ObjectStore, settings: Settings):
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
