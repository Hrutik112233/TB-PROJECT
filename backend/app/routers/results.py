from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import constants as C
from ..audit import record
from ..db import utcnow
from ..deps import client_ip, get_current_user, get_db, load_encounter
from ..models import Encounter, ModelVersion, Referral, Result, Review, User
from ..rules import effective_recommendation
from ..schemas import ReferralIn, ReviewIn, referral_out, result_out, review_out

router = APIRouter(tags=["results"])

# Allowed referral transitions (SPEC §6.2). A completed referral is final.
REFERRAL_TRANSITIONS = {
    C.REFERRAL_RECOMMENDED: {C.REFERRAL_REFERRED, C.REFERRAL_DECLINED},
    C.REFERRAL_DECLINED: {C.REFERRAL_REFERRED},
    C.REFERRAL_REFERRED: {C.REFERRAL_COMPLETED},
}


def _latest_result(db: Session, enc: Encounter) -> Result:
    if enc.latest_result_id is None:
        raise HTTPException(404, "no result yet")
    return db.get(Result, enc.latest_result_id)


def _latest_review(db: Session, enc: Encounter) -> Review | None:
    return db.scalar(select(Review).where(Review.encounter_id == enc.id).order_by(Review.created_at.desc()))


@router.get("/encounters/{encounter_id}/result")
def latest_result(encounter_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    enc = load_encounter(db, user, encounter_id, allow_roles=(C.HEALTH_WORKER, C.CLINICIAN))
    result = _latest_result(db, enc)
    mv = db.get(ModelVersion, result.model_version_id)
    review = _latest_review(db, enc)
    return {
        **result_out(result, mv),
        "effective_recommendation": effective_recommendation(
            result.recommendation, review_out(review) if review else None),
        "review": review_out(review) if review else None,
    }


@router.get("/encounters/{encounter_id}/results")
def result_history(encounter_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    enc = load_encounter(db, user, encounter_id, allow_roles=(C.HEALTH_WORKER, C.CLINICIAN))
    rows = db.scalars(select(Result).where(Result.encounter_id == enc.id).order_by(Result.created_at.desc())).all()
    return [result_out(r, db.get(ModelVersion, r.model_version_id)) for r in rows]


@router.post("/encounters/{encounter_id}/referrals")
def upsert_referral(encounter_id: str, body: ReferralIn, request: Request,
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    enc = load_encounter(db, user, encounter_id, allow_roles=(C.HEALTH_WORKER, C.CLINICIAN))
    if enc.status != C.COMPLETE:
        raise HTTPException(409, "referral is available once a result is complete")
    if body.status == C.REFERRAL_REFERRED:
        if body.test_type is None:
            raise HTTPException(422, "test_type is required when referring")
        if body.test_type == "other" and not body.test_type_other:
            raise HTTPException(422, "test_type_other is required when test_type is other")

    now = utcnow()
    referral = db.scalar(select(Referral).where(Referral.encounter_id == enc.id))
    if referral is None:
        if body.status not in (C.REFERRAL_REFERRED, C.REFERRAL_DECLINED):
            raise HTTPException(409, "no referral to update")
        referral = Referral(encounter_id=enc.id, result_id=enc.latest_result_id, status=C.REFERRAL_RECOMMENDED)
        db.add(referral)
        db.flush()
        action = "referral.create"
    else:
        allowed = REFERRAL_TRANSITIONS.get(referral.status, set())
        if body.status not in allowed:
            raise HTTPException(409, f"cannot move referral from {referral.status} to {body.status}")
        action = "referral.update"

    previous = referral.status
    referral.status = body.status
    if body.status == C.REFERRAL_REFERRED:
        referral.test_type = body.test_type
        referral.test_type_other = body.test_type_other if body.test_type == "other" else None
        referral.referred_by = user.id
        referral.referred_at = now
    elif body.status == C.REFERRAL_COMPLETED:
        referral.completed_at = now

    record(db, action=action, object_type="referral", object_id=referral.id, actor=user,
           ip_address=client_ip(request),
           details={"encounter_id": enc.id, "from": previous, "to": body.status, "test_type": body.test_type})
    db.commit()
    return referral_out(referral)


@router.post("/encounters/{encounter_id}/reviews", status_code=201)
def create_review(encounter_id: str, body: ReviewIn, request: Request,
                  user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    enc = load_encounter(db, user, encounter_id, allow_roles=(C.CLINICIAN,))
    if enc.status != C.COMPLETE:
        raise HTTPException(409, "encounter has no complete result to review")
    result = _latest_result(db, enc)
    original = result.recommendation

    if body.decision == C.REVIEW_CONFIRM:
        if body.new_recommendation not in (None, original):
            raise HTTPException(422, "a CONFIRM decision cannot change the recommendation")
        new = original
        note = body.note
    else:
        if body.new_recommendation is None or body.new_recommendation == original:
            raise HTTPException(422, "an OVERRIDE needs a different new_recommendation")
        if not body.note:
            raise HTTPException(422, "a note is required when overriding")
        new = body.new_recommendation
        note = body.note

    review = Review(
        encounter_id=enc.id,
        reviewer_id=user.id,
        original_recommendation=original,
        decision=body.decision,
        new_recommendation=new,
        note=note,
    )
    db.add(review)
    db.flush()

    if new == C.REC_REFER and db.scalar(select(Referral.id).where(Referral.encounter_id == enc.id)) is None:
        db.add(Referral(encounter_id=enc.id, result_id=result.id, status=C.REFERRAL_RECOMMENDED))

    record(db, action="review.create", object_type="review", object_id=review.id, actor=user,
           ip_address=client_ip(request), model_version_id=result.model_version_id,
           details={"encounter_id": enc.id, "decision": body.decision,
                    "original": original, "new": new})
    db.commit()
    return review_out(review)
