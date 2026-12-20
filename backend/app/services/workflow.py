"""Referral progression and clinician review (SPEC §6.2, §7.2, §7.4)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import constants as C
from ..audit import record
from ..db import utcnow
from ..errors import Conflict, Unprocessable
from ..models import Encounter, Referral, Review, User
from .results import latest_result


def latest_review(db: Session, enc: Encounter) -> Review | None:
    return db.scalar(select(Review).where(Review.encounter_id == enc.id).order_by(Review.created_at.desc()))


# Allowed referral transitions. A completed referral is final.
REFERRAL_TRANSITIONS = {
    C.REFERRAL_RECOMMENDED: {C.REFERRAL_REFERRED, C.REFERRAL_DECLINED},
    C.REFERRAL_DECLINED: {C.REFERRAL_REFERRED},
    C.REFERRAL_REFERRED: {C.REFERRAL_COMPLETED},
}


def upsert_referral(db: Session, enc: Encounter, actor: User, *, status: str, test_type: str | None,
                    test_type_other: str | None, ip: str | None) -> Referral:
    if enc.status != C.COMPLETE:
        raise Conflict("referral is available once a result is complete")
    if status == C.REFERRAL_REFERRED:
        if test_type is None:
            raise Unprocessable("test_type is required when referring")
        if test_type == "other" and not test_type_other:
            raise Unprocessable("test_type_other is required when test_type is other")

    now = utcnow()
    referral = db.scalar(select(Referral).where(Referral.encounter_id == enc.id))
    if referral is None:
        if status not in (C.REFERRAL_REFERRED, C.REFERRAL_DECLINED):
            raise Conflict("no referral to update")
        referral = Referral(encounter_id=enc.id, result_id=enc.latest_result_id, status=C.REFERRAL_RECOMMENDED)
        db.add(referral)
        db.flush()
        action = "referral.create"
    else:
        if status not in REFERRAL_TRANSITIONS.get(referral.status, set()):
            raise Conflict(f"cannot move referral from {referral.status} to {status}")
        action = "referral.update"

    previous = referral.status
    referral.status = status
    if status == C.REFERRAL_REFERRED:
        referral.test_type = test_type
        referral.test_type_other = test_type_other if test_type == "other" else None
        referral.referred_by = actor.id
        referral.referred_at = now
    elif status == C.REFERRAL_COMPLETED:
        referral.completed_at = now

    record(db, action=action, object_type="referral", object_id=referral.id, actor=actor, ip_address=ip,
           details={"encounter_id": enc.id, "from": previous, "to": status, "test_type": test_type})
    db.commit()
    return referral


def create_review(db: Session, enc: Encounter, actor: User, *, decision: str, new_recommendation: str | None,
                  note: str | None, ip: str | None) -> Review:
    if enc.status != C.COMPLETE:
        raise Conflict("encounter has no complete result to review")
    result = latest_result(db, enc)
    original = result.recommendation

    if decision == C.REVIEW_CONFIRM:
        if new_recommendation not in (None, original):
            raise Unprocessable("a CONFIRM decision cannot change the recommendation")
        new = original
    else:
        if new_recommendation is None or new_recommendation == original:
            raise Unprocessable("an OVERRIDE needs a different new_recommendation")
        if not note:
            raise Unprocessable("a note is required when overriding")
        new = new_recommendation

    review = Review(
        encounter_id=enc.id,
        reviewer_id=actor.id,
        original_recommendation=original,
        decision=decision,
        new_recommendation=new,
        note=note,
    )
    db.add(review)
    db.flush()

    if new == C.REC_REFER and db.scalar(select(Referral.id).where(Referral.encounter_id == enc.id)) is None:
        db.add(Referral(encounter_id=enc.id, result_id=result.id, status=C.REFERRAL_RECOMMENDED))

    record(db, action="review.create", object_type="review", object_id=review.id, actor=actor, ip_address=ip,
           model_version_id=result.model_version_id,
           details={"encounter_id": enc.id, "decision": decision, "original": original, "new": new})
    db.commit()
    return review
