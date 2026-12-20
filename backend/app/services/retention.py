"""Retention: delete audio older than the configured period, keep the metadata row (SPEC §4.3)."""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import record
from ..db import utcnow
from ..models import Recording
from .storage import LocalObjectStore


def purge_expired_audio(db: Session, store: LocalObjectStore, retention_days: int) -> int:
    cutoff = utcnow() - timedelta(days=retention_days)
    recs = db.scalars(
        select(Recording).where(Recording.purged_at.is_(None), Recording.created_at < cutoff)
    ).all()
    now = utcnow()
    for rec in recs:
        store.delete(rec.object_key)
        rec.purged_at = now
    if recs:
        record(db, action="retention.purge", object_type="recording", details={"count": len(recs)})
    db.commit()
    return len(recs)
