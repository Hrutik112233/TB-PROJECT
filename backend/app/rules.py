"""Risk category and recommendation mapping (SPEC §5.6). Pure functions, no I/O.

Thresholds come from the model version's config snapshot, never from constants here.
"""

from . import constants as C


def categorize(probability: float, confidence_band: str, thresholds: dict) -> tuple[str, str]:
    """Return (risk_category, recommendation)."""
    if confidence_band == C.BAND_LOW:
        return C.RISK_UNCERTAIN, C.REC_REVIEW
    if probability >= thresholds["t_high"]:
        return C.RISK_HIGH, C.REC_REFER
    if probability >= thresholds["t_elevated"]:
        return C.RISK_ELEVATED, C.REC_REFER
    return C.RISK_LOW, C.REC_NO_REFERRAL


def effective_recommendation(result_recommendation: str, review: dict | None) -> str:
    """A clinician override supersedes the model recommendation in views (SPEC §7.4)."""
    if review and review["decision"] == C.REVIEW_OVERRIDE and review["new_recommendation"]:
        return review["new_recommendation"]
    return result_recommendation


def backoff_seconds(attempt: int, base: float, cap: float) -> float:
    """Exponential backoff: base, 2*base, 4*base ... capped (SPEC §6.1)."""
    return min(base * (2 ** max(attempt - 1, 0)), cap)
