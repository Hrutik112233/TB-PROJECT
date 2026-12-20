from pathlib import Path

import numpy as np
import pytest

from helpers import cough_like, wav_bytes
from tbml import pipeline
from tbml.config import load_config
from tbml.model import LogisticBranch, Model

CFG = load_config()
PLACEHOLDER = Path(__file__).resolve().parents[1] / "models" / "dev-placeholder"
ANSWERS = {
    "cough_duration_weeks": 8,
    "fever": True,
    "fever_duration_days": 10,
    "night_sweats": True,
    "weight_loss": True,
    "chest_pain": False,
    "fatigue": True,
}


def test_placeholder_model_loads_and_is_flagged():
    model = Model.load(PLACEHOLDER)
    assert model.is_placeholder
    assert model.artifact_hash.startswith("sha256:")
    assert set(model.branches) == {"symptoms"}


def test_placeholder_result_is_low_confidence_without_audio_branch():
    model = Model.load(PLACEHOLDER)
    recs = [wav_bytes(cough_like(seed=i)) for i in range(3)]
    result = pipeline.run_prediction(model, CFG, recs, ANSWERS)
    assert result["confidence_band"] == "LOW"
    assert "audio_branch_absent" in result["confidence_reasons"]
    assert 0 <= result["risk_probability"] <= 1
    assert result["audio"]["probability"] is None


def test_factors_are_ranked_and_explained():
    model = Model.load(PLACEHOLDER)
    recs = [wav_bytes(cough_like(seed=0))]
    result = pipeline.run_prediction(model, CFG, recs, ANSWERS)
    factors = result["factors"]
    assert 1 <= len(factors) <= CFG["factors"]["top_n"]
    for f in factors:
        assert f["label"] and f["direction"] in {"increases_risk", "decreases_risk"}
        assert f["strength"] in {"strong", "moderate", "weak"}
    assert all(f["source"] == "symptoms" for f in factors)


def test_no_usable_audio_raises():
    model = Model.load(PLACEHOLDER)
    with pytest.raises(pipeline.NoUsableAudioError):
        pipeline.run_prediction(model, CFG, [wav_bytes(np.zeros(6 * 16000, dtype=np.float32))], ANSWERS)


def _branch(n: int, coef_value: float, intercept: float) -> LogisticBranch:
    return LogisticBranch(
        feature_names=[f"f{i}" for i in range(n)],
        mean=np.zeros(n), scale=np.ones(n),
        coef=np.full(n, coef_value), intercept=intercept,
    )


def test_branch_disagreement_flags_low_confidence():
    cfg = CFG
    # Audio strongly positive, symptoms strongly negative.
    probs = {"audio": 0.9, "symptoms": 0.05}
    band, reasons = pipeline._confidence(0.47, probs, 5, 0.35, cfg)
    assert band == "LOW" and "branches_disagree" in reasons


def test_agreeing_confident_branches_are_high_confidence():
    probs = {"audio": 0.05, "symptoms": 0.08}
    band, reasons = pipeline._confidence(0.065, probs, 5, 0.35, cfg=CFG)
    assert band == "HIGH" and reasons == []


def test_near_threshold_and_few_recordings_are_flagged():
    probs = {"audio": 0.36, "symptoms": 0.34}
    band, reasons = pipeline._confidence(0.35, probs, 2, 0.35, cfg=CFG)
    assert band == "LOW"
    assert "near_threshold" in reasons and "few_usable_recordings" in reasons


def test_fusion_uses_available_branch_weights_only():
    assert pipeline._fuse({"symptoms": 0.4}, {"audio": 0.5, "symptoms": 0.5}) == pytest.approx(0.4)
    assert pipeline._fuse({"audio": 0.2, "symptoms": 0.6}, {"audio": 0.25, "symptoms": 0.75}) == pytest.approx(0.5)
