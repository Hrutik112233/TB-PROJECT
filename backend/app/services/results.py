"""Storing model output as an immutable result, and the referral it may trigger (SPEC §4.1, §5.6)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import constants as C
from ..audit import record
from ..errors import NotFound
from ..models import Encounter, ModelVersion, Referral, Result
from ..rules import categorize


def latest_result(db: Session, enc: Encounter) -> Result:
    result = db.get(Result, enc.latest_result_id) if enc.latest_result_id else None
    if result is None:
        raise NotFound("no result yet")
    return result


def results_for(db: Session, enc: Encounter) -> list[Result]:
    return list(db.scalars(select(Result).where(Result.encounter_id == enc.id).order_by(Result.created_at.desc())).all())


def store_result(db: Session, enc: Encounter, mv: ModelVersion, out: dict) -> Result:
    """Turn raw model output into a stored result, update the encounter, and audit it.

    Category and recommendation are derived here from the model version's thresholds.
    """
    category, recommendation = categorize(out["risk_probability"], out["confidence_band"],
                                          mv.config_snapshot["thresholds"])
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
        ensure_referral(db, enc, result.id)

    record(
        db,
        action="result.create",
        object_type="result",
        object_id=result.id,
        site_id=enc.site_id,
        model_version_id=mv.id,
        details={"category": category, "confidence": out["confidence_band"], "recommendation": recommendation},
    )
    return result


def ensure_referral(db: Session, enc: Encounter, result_id: str) -> Referral:
    """Create the single referral row for an encounter, or point an unactioned one at the new result."""
    referral = db.scalar(select(Referral).where(Referral.encounter_id == enc.id))
    if referral is None:
        referral = Referral(encounter_id=enc.id, result_id=result_id, status=C.REFERRAL_RECOMMENDED)
        db.add(referral)
    elif referral.status == C.REFERRAL_RECOMMENDED:
        referral.result_id = result_id
    return referral
