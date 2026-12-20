"""End-to-end prediction: audio branch + symptom branch -> late fusion -> uncertainty -> factors."""

import time

import numpy as np

from . import audio, symptoms
from .model import Model


class NoUsableAudioError(ValueError):
    pass


def _fuse(probs: dict[str, float], weights: dict[str, float]) -> float:
    present = {k: weights[k] for k in probs}
    total = sum(present.values())
    return sum(probs[k] * present[k] for k in probs) / total


def _confidence(
    risk: float,
    branch_probs: dict[str, float],
    usable_recordings: int,
    threshold: float,
    cfg: dict,
) -> tuple[str, list[str]]:
    u = cfg["uncertainty"]
    reasons: list[str] = []
    if abs(risk - threshold) < u["delta"]:
        reasons.append("near_threshold")
    if "audio" in branch_probs and "symptoms" in branch_probs:
        a, s = branch_probs["audio"], branch_probs["symptoms"]
        beyond = abs(a - threshold) > u["epsilon"] and abs(s - threshold) > u["epsilon"]
        if beyond and (a >= threshold) != (s >= threshold):
            reasons.append("branches_disagree")
    if "audio" not in branch_probs:
        reasons.append("audio_branch_absent")
    elif usable_recordings < u["min_usable_recordings"]:
        reasons.append("few_usable_recordings")
    return ("LOW" if reasons else "HIGH"), reasons


def _strength(share: float, cfg: dict) -> str:
    f = cfg["factors"]
    if share >= f["strong_share"]:
        return "strong"
    if share >= f["moderate_share"]:
        return "moderate"
    return "weak"


def _factors(
    model: Model,
    cfg: dict,
    answers: dict,
    contributions: dict[str, np.ndarray],
    segments_used: int,
) -> list[dict]:
    """Ranked, plain-language contributing factors (NFR-7)."""
    labels = {f["key"]: f["label"] for f in cfg["symptoms"]["fields"]}
    candidates: list[dict] = []

    if "symptoms" in contributions:
        names = model.branches["symptoms"].feature_names
        for name, c in zip(names, contributions["symptoms"]):
            if name.endswith("__unknown") or c == 0:
                continue
            key = name
            raw = answers.get(key)
            value = ("yes" if raw else "no") if isinstance(raw, bool) else str(raw)
            candidates.append({
                "source": "symptoms",
                "feature": key,
                "label": labels[key],
                "direction": "increases_risk" if c > 0 else "decreases_risk",
                "value": value,
                "_abs": abs(float(c)),
            })

    if "audio" in contributions:
        total = float(contributions["audio"].sum())
        if total != 0:
            candidates.append({
                "source": "audio",
                "feature": "cough_sound_pattern",
                "label": "Cough sound pattern",
                "direction": "increases_risk" if total > 0 else "decreases_risk",
                "value": f"{segments_used} cough segments analysed",
                "_abs": abs(total),
            })

    total_abs = sum(c["_abs"] for c in candidates) or 1.0
    candidates.sort(key=lambda c: c["_abs"], reverse=True)
    top = candidates[: cfg["factors"]["top_n"]]
    for c in top:
        c["strength"] = _strength(c["_abs"] / total_abs, cfg)
        del c["_abs"]
    return top


def run_prediction(
    model: Model,
    cfg: dict,
    recordings: list[bytes],
    answers: dict,
    timings: dict[str, float] | None = None,
) -> dict:
    timings = {} if timings is None else timings
    schema = cfg["symptoms"]

    t0 = time.perf_counter()
    analyses = [audio.analyse_recording(data, cfg) for data in recordings]
    usable = [a for a in analyses if a.quality.passed and a.features is not None]
    timings["audio"] = round((time.perf_counter() - t0) * 1000)
    if not usable:
        raise NoUsableAudioError("no recording passed quality checks and contained cough segments")

    probs: dict[str, float] = {}
    contributions: dict[str, np.ndarray] = {}
    segments_used = sum(len(a.segments) for a in usable)

    t0 = time.perf_counter()
    if "audio" in model.branches:
        all_features = np.vstack([a.features for a in usable])
        vector = audio.pool_segments(all_features)
        p, c = model.branches["audio"].score(vector)
        probs["audio"], contributions["audio"] = p, c
    timings["audio_model"] = round((time.perf_counter() - t0) * 1000)

    t0 = time.perf_counter()
    symptoms.validate_answers(answers, schema)
    names, vector = symptoms.encode(answers, schema)
    if names != model.branches["symptoms"].feature_names:
        raise RuntimeError("symptom feature layout does not match model artifact")
    p, c = model.branches["symptoms"].score(vector)
    probs["symptoms"], contributions["symptoms"] = p, c
    timings["symptom_model"] = round((time.perf_counter() - t0) * 1000)

    t0 = time.perf_counter()
    risk = _fuse(probs, model.fusion_weights)
    band, reasons = _confidence(
        risk, probs, len(usable), model.thresholds["decision"], cfg
    )
    factors = _factors(model, cfg, answers, contributions, segments_used)
    timings["fusion"] = round((time.perf_counter() - t0) * 1000)

    return {
        "risk_probability": round(risk, 4),
        "audio": {
            "probability": round(probs["audio"], 4) if "audio" in probs else None,
            "segments_used": segments_used,
            "recordings_usable": len(usable),
        },
        "symptoms": {"probability": round(probs["symptoms"], 4)},
        "confidence_band": band,
        "confidence_reasons": reasons,
        "factors": factors,
        "stage_timings_ms": timings,
    }
