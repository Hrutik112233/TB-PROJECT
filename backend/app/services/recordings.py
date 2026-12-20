"""Cough recordings: validated upload, quality check, removal and audited playback (SPEC §5.1, §4.1)."""

import hashlib
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import constants as C
from ..audit import record
from ..config import Settings
from ..errors import Conflict, TooLarge, Unprocessable
from ..models import Encounter, Recording, User, new_id
from ..ports import InferenceService, ObjectStore
from .access import load_encounter
from .ml_client import MLUnavailable
from .processing import check_recording_quality


class RecordingService:
    def __init__(self, db: Session, settings: Settings, ml: InferenceService, store: ObjectStore):
        self.db = db
        self.settings = settings
        self.ml = ml
        self.store = store

    def upload(self, user: User, enc: Encounter, *, filename: str, data: bytes, source: str,
               ip: str | None) -> Recording:
        if enc.status != C.DRAFT:
            raise Conflict("encounter is locked after submission")
        if source not in ("browser", "upload"):
            raise Unprocessable("source must be 'browser' or 'upload'")
        ext = Path(filename).suffix.lower()
        if ext not in C.ALLOWED_AUDIO_EXTENSIONS:
            raise Unprocessable(f"unsupported audio type; allowed: {', '.join(C.ALLOWED_AUDIO_EXTENSIONS)}")
        if len(data) == 0:
            raise Unprocessable("empty file")
        if len(data) > self._limit_bytes:
            raise TooLarge(f"file exceeds {self.settings.audio_max_mb} MB")

        active = self._active_count(enc.id)
        if active >= self.settings.max_recordings:
            raise Conflict(f"maximum of {self.settings.max_recordings} recordings reached")
        seq = (self.db.scalar(select(func.max(Recording.seq)).where(Recording.encounter_id == enc.id)) or 0) + 1

        rec_id = new_id()  # assigned up front: the object key needs it before the row is flushed
        rec = Recording(
            id=rec_id,
            encounter_id=enc.id,
            seq=seq,
            source=source,
            object_key=f"encounters/{enc.id}/{rec_id}{ext}",
            original_filename=filename[:255],
            size_bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
        )
        self.db.add(rec)
        self.db.flush()
        self.store.put(rec.object_key, data)  # store first: a failed check must never lose the original

        try:
            check_recording_quality(self.db, self.ml, self.store, rec)
        except MLUnavailable:
            pass  # stays pending; checked on submit or by the worker

        record(self.db, action="recording.upload", object_type="recording", object_id=rec.id, actor=user,
               ip_address=ip, details={"encounter_id": enc.id, "seq": seq, "quality_status": rec.quality_status})
        self.db.commit()
        return rec

    def delete(self, user: User, rec: Recording, ip: str | None) -> None:
        enc = load_encounter(self.db, user, rec.encounter_id, allow_roles=(C.HEALTH_WORKER,))
        if enc.status != C.DRAFT:
            raise Conflict("encounter is locked after submission")
        self.store.delete(rec.object_key)
        self.db.delete(rec)
        record(self.db, action="recording.delete", object_type="recording", object_id=rec.id, actor=user,
               ip_address=ip, details={"encounter_id": enc.id})
        self.db.commit()

    def playable_audio(self, user: User, rec: Recording, ip: str | None) -> bytes:
        """Audio bytes for a role allowed to listen. Every play is audited (SPEC §4.1)."""
        load_encounter(self.db, user, rec.encounter_id, allow_roles=(C.HEALTH_WORKER, C.CLINICIAN))
        record(self.db, action="recording.play", object_type="recording", object_id=rec.id, actor=user,
               ip_address=ip, details={"encounter_id": rec.encounter_id})
        self.db.commit()
        return self.store.get(rec.object_key)

    @property
    def _limit_bytes(self) -> int:
        return self.settings.audio_max_mb * 1024 * 1024

    def _active_count(self, encounter_id: str) -> int:
        return self.db.scalar(select(func.count(Recording.id)).where(
            Recording.encounter_id == encounter_id, Recording.purged_at.is_(None))) or 0
