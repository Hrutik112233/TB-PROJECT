"""Append-only audit trail (NFR-6, NFR-2). Every risk output, referral, review,
audio access, export, login and user change goes through `record`."""

import uuid

from sqlalchemy.orm import Session

from .models import AuditLog, User
from .db import utcnow


def record(
    db: Session,
    *,
    action: str,
    object_type: str,
    object_id: str | None = None,
    actor: User | None = None,
    site_id: str | None = None,
    model_version_id: str | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
    details: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            occurred_at=utcnow(),
            actor_id=actor.id if actor else None,
            actor_role=actor.role if actor else "system",
            site_id=site_id if site_id is not None else (actor.site_id if actor else None),
            action=action,
            object_type=object_type,
            object_id=object_id,
            model_version_id=model_version_id,
            request_id=request_id or str(uuid.uuid4()),
            ip_address=ip_address,
            # Never store audio bytes, symptom values or patient IDs here (SPEC §9.2).
            details=details or {},
        )
    )
