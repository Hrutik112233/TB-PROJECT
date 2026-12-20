from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from .. import constants as C
from ..deps import client_ip, get_current_user, get_db
from ..models import ModelVersion, User
from ..rules import effective_recommendation
from ..schemas import ReferralIn, ReviewIn, referral_out, result_out, review_out
from ..services.access import load_encounter
from ..services.results import latest_result, results_for
from ..services.workflow import create_review, latest_review, upsert_referral

router = APIRouter(tags=["results"])


@router.get("/encounters/{encounter_id}/result")
def latest_result_view(encounter_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    enc = load_encounter(db, user, encounter_id, allow_roles=(C.HEALTH_WORKER, C.CLINICIAN))
    result = latest_result(db, enc)
    mv = db.get(ModelVersion, result.model_version_id)
    review = latest_review(db, enc)
    review_view = review_out(review) if review else None
    return {
        **result_out(result, mv),
        "effective_recommendation": effective_recommendation(result.recommendation, review_view),
        "review": review_view,
    }


@router.get("/encounters/{encounter_id}/results")
def result_history(encounter_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    enc = load_encounter(db, user, encounter_id, allow_roles=(C.HEALTH_WORKER, C.CLINICIAN))
    return [result_out(r, db.get(ModelVersion, r.model_version_id)) for r in results_for(db, enc)]


@router.post("/encounters/{encounter_id}/referrals")
def referral_update(encounter_id: str, body: ReferralIn, request: Request,
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    enc = load_encounter(db, user, encounter_id, allow_roles=(C.HEALTH_WORKER, C.CLINICIAN))
    referral = upsert_referral(db, enc, user, status=body.status, test_type=body.test_type,
                               test_type_other=body.test_type_other, ip=client_ip(request))
    return referral_out(referral)


@router.post("/encounters/{encounter_id}/reviews", status_code=201)
def review_create(encounter_id: str, body: ReviewIn, request: Request,
                  user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    enc = load_encounter(db, user, encounter_id, allow_roles=(C.CLINICIAN,))
    review = create_review(db, enc, user, decision=body.decision, new_recommendation=body.new_recommendation,
                           note=body.note, ip=client_ip(request))
    return review_out(review)
