import pytest

from app import constants as C
from app.rules import backoff_seconds, categorize, effective_recommendation

THRESHOLDS = {"decision": 0.35, "t_elevated": 0.35, "t_high": 0.6}


@pytest.mark.parametrize("p, band, category, rec", [
    (0.10, C.BAND_HIGH, C.RISK_LOW, C.REC_NO_REFERRAL),
    (0.40, C.BAND_HIGH, C.RISK_ELEVATED, C.REC_REFER),
    (0.75, C.BAND_HIGH, C.RISK_HIGH, C.REC_REFER),
    (0.10, C.BAND_LOW, C.RISK_UNCERTAIN, C.REC_REVIEW),  # uncertainty wins over the bands
    (0.90, C.BAND_LOW, C.RISK_UNCERTAIN, C.REC_REVIEW),
])
def test_categorize(p, band, category, rec):
    assert categorize(p, band, THRESHOLDS) == (category, rec)


def test_thresholds_come_from_snapshot_not_constants():
    shifted = {"decision": 0.5, "t_elevated": 0.5, "t_high": 0.9}
    assert categorize(0.40, C.BAND_HIGH, shifted) == (C.RISK_LOW, C.REC_NO_REFERRAL)


def test_override_supersedes_model_recommendation():
    review = {"decision": C.REVIEW_OVERRIDE, "new_recommendation": C.REC_REFER}
    assert effective_recommendation(C.REC_NO_REFERRAL, review) == C.REC_REFER


def test_confirm_keeps_model_recommendation():
    review = {"decision": C.REVIEW_CONFIRM, "new_recommendation": C.REC_NO_REFERRAL}
    assert effective_recommendation(C.REC_NO_REFERRAL, review) == C.REC_NO_REFERRAL


def test_backoff_is_exponential_and_capped():
    assert [backoff_seconds(n, 1, 300) for n in (1, 2, 3, 4)] == [1, 2, 4, 8]
    assert backoff_seconds(20, 1, 300) == 300
