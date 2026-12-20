"""Dashboard metrics, aggregate CSV export and the audit log view (SPEC §9.2, §9.3, §7.3)."""

import csv
import io
import statistics
from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import constants as C
from ..audit import record
from ..db import as_utc
from ..models import AuditLog, Encounter, Referral, Result, Site, User
from .access import site_scope


def scoped_encounters(db: Session, user: User, date_from: date | None, date_to: date | None,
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


def aggregate(db: Session, encounters: list[Encounter]) -> dict:
    """SPEC §9.3 metrics. No patient or encounter identifiers leave this function."""
    complete = [e for e in encounters if e.status == C.COMPLETE]
    result_ids = [e.latest_result_id for e in complete if e.latest_result_id]
    results = {r.id: r for r in db.scalars(select(Result).where(Result.id.in_(result_ids))).all()} if result_ids else {}

    categories: dict[str, int] = defaultdict(int)
    durations: list[float] = []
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

    durations.sort()
    p95 = durations[min(len(durations) - 1, int(0.95 * len(durations)))] if durations else None
    return {
        "encounters_created": len(encounters),
        "encounters_submitted": sum(1 for e in encounters if e.status != C.DRAFT),
        "encounters_complete": len(complete),
        "encounters_failed": sum(1 for e in encounters if e.status == C.FAILED),
        "risk_categories": dict(categories),
        "flagged_uncertain_rate": _ratio(categories.get(C.RISK_UNCERTAIN, 0), len(complete)),
        "referral_rate": _ratio(len(referred), len(complete)),
        "referral_completion_rate": _ratio(len(completed), len(referred)),
        "median_seconds_to_result": round(statistics.median(durations), 1) if durations else None,
        "p95_seconds_to_result": round(p95, 1) if p95 is not None else None,
        "active_health_workers": len({e.created_by for e in encounters}),
    }


def _ratio(a: int, b: int) -> float | None:
    return round(a / b, 4) if b else None


EXPORT_COLUMNS = [
    "site_code", "from", "to", "encounters_created", "encounters_submitted", "encounters_complete",
    "encounters_failed", "flagged_uncertain_rate", "referral_rate", "referral_completion_rate",
]


def export_csv(db: Session, user: User, date_from: date | None, date_to: date | None, ip: str | None) -> str:
    """One row per site. Contains no identifiers. The export itself is audited."""
    by_site: dict[str, list[Encounter]] = defaultdict(list)
    for e in scoped_encounters(db, user, date_from, date_to):
        by_site[e.site_id].append(e)

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=EXPORT_COLUMNS)
    writer.writeheader()
    for site_id, rows in sorted(by_site.items()):
        site = db.get(Site, site_id)
        agg = aggregate(db, rows)
        writer.writerow({
            "site_code": site.code if site else "",
            "from": date_from.isoformat() if date_from else "",
            "to": date_to.isoformat() if date_to else "",
            **{k: agg[k] for k in EXPORT_COLUMNS[3:]},
        })

    record(db, action="export.create", object_type="export", actor=user, ip_address=ip,
           details={"rows": len(by_site),
                    "from": date_from.isoformat() if date_from else None,
                    "to": date_to.isoformat() if date_to else None})
    db.commit()
    return buf.getvalue()


def audit_page(db: Session, user: User, before: int | None, limit: int) -> tuple[list[AuditLog], int | None]:
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    scope = site_scope(user)
    if scope is not None:
        stmt = stmt.where(AuditLog.site_id == scope)
    if before is not None:
        stmt = stmt.where(AuditLog.id < before)
    rows = list(db.scalars(stmt).all())
    return rows, (rows[-1].id if len(rows) == limit else None)
