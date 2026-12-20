"""Train the baseline symptom + audio logistic-regression branches and write a model artifact.

Input: a CSV with columns
    patient_id, split (train|val|test), label (0|1),
    audio_path (optional; one encounter-level set of WAVs separated by ';'),
    and one column per symptom key in config/pipeline.json.

Usage (from ml/):
    python -m training.train --manifest data/manifest.csv --out models/candidate-1 \
        --version 1.0.0 --sensitivity-min 0.90

The script refuses to run if any patient appears in more than one split (SPEC §8.4).
Thresholds are picked on the validation split. t_high is NOT tuned here; it must be
set with the supervisor and is written as a required argument.
"""

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression

from tbml import audio, symptoms
from tbml.config import load_config
from tbml.metrics import binary_metrics, patients_in_multiple_splits
from tbml.pipeline import NoUsableAudioError


def _parse_symptom_cell(value: str, field: dict):
    if value is None or value.strip() == "":
        return None
    if field["kind"] == "bool":
        return value.strip().lower() in {"1", "true", "yes", "y"}
    return float(value)


def load_rows(path: Path, cfg: dict) -> list[dict]:
    rows = []
    with path.open(newline="", encoding="utf-8") as fh:
        for raw in csv.DictReader(fh):
            answers = {
                f["key"]: _parse_symptom_cell(raw.get(f["key"], ""), f)
                for f in cfg["symptoms"]["fields"]
            }
            answers = {k: v for k, v in answers.items() if v is not None}
            rows.append({
                "patient_id": raw["patient_id"],
                "split": raw["split"],
                "label": int(raw["label"]),
                "audio_paths": [p for p in (raw.get("audio_path") or "").split(";") if p],
                "answers": answers,
            })
    return rows


def audio_vector(paths: list[str], cfg: dict) -> np.ndarray | None:
    feats = []
    for p in paths:
        analysis = audio.analyse_recording(Path(p).read_bytes(), cfg)
        if analysis.quality.passed and analysis.features is not None:
            feats.append(analysis.features)
    if not feats:
        return None
    return audio.pool_segments(np.vstack(feats))


def fit_branch(X: np.ndarray, y: np.ndarray, names: list[str], seed: int) -> dict:
    mean = X.mean(axis=0)
    scale = X.std(axis=0)
    scale[scale == 0] = 1.0
    model = LogisticRegression(max_iter=5000, random_state=seed)
    model.fit((X - mean) / scale, y)
    return {
        "feature_names": names,
        "mean": mean.tolist(),
        "scale": scale.tolist(),
        "coef": model.coef_[0].tolist(),
        "intercept": float(model.intercept_[0]),
    }


def pick_threshold(y: np.ndarray, p: np.ndarray, sensitivity_min: float) -> float:
    """Highest threshold whose validation sensitivity still meets the target."""
    best = 0.0
    for t in np.unique(np.round(p, 4)):
        if binary_metrics(y, p, float(t))["sensitivity"] >= sensitivity_min:
            best = max(best, float(t))
    return best


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--version", required=True)
    ap.add_argument("--sensitivity-min", type=float, required=True)
    ap.add_argument("--t-high", type=float, required=True, help="set with supervisor")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args(argv)

    cfg = load_config()
    rows = load_rows(args.manifest, cfg)

    leaks = patients_in_multiple_splits([r["patient_id"] for r in rows], [r["split"] for r in rows])
    if leaks:
        print(f"ERROR: patients appear in more than one split: {leaks[:10]}", file=sys.stderr)
        return 2

    schema = cfg["symptoms"]
    for r in rows:
        symptoms.validate_answers(r["answers"], schema)
    names, _ = symptoms.encode(rows[0]["answers"], schema)
    sym_X = np.vstack([symptoms.encode(r["answers"], schema)[1] for r in rows])
    y = np.array([r["label"] for r in rows])
    split = np.array([r["split"] for r in rows])

    branches = {}
    sym_branch = fit_branch(sym_X[split == "train"], y[split == "train"], names, args.seed)
    branches["symptoms"] = sym_branch

    audio_rows = [r for r in rows if r["audio_paths"]]
    audio_probs_all = None
    if audio_rows:
        aud = [(r, audio_vector(r["audio_paths"], cfg)) for r in audio_rows]
        aud = [(r, v) for r, v in aud if v is not None]
        if aud:
            a_names = [f"audio_{i}" for i in range(len(aud[0][1]))]
            A = np.vstack([v for _, v in aud])
            ay = np.array([r["label"] for r, _ in aud])
            asplit = np.array([r["split"] for r, _ in aud])
            branches["audio"] = fit_branch(A[asplit == "train"], ay[asplit == "train"], a_names, args.seed)

    def score(branch: dict, X: np.ndarray) -> np.ndarray:
        z = (X - np.array(branch["mean"])) / np.array(branch["scale"])
        logit = z @ np.array(branch["coef"]) + branch["intercept"]
        return 1 / (1 + np.exp(-logit))

    p_sym = score(sym_branch, sym_X)
    if "audio" in branches:
        sel = [i for i, r in enumerate(rows) if r["audio_paths"]]
        p_aud_full = np.full(len(rows), np.nan)
        for i in sel:
            v = audio_vector(rows[i]["audio_paths"], cfg)
            if v is not None:
                p_aud_full[i] = score(branches["audio"], v[None, :])[0]
        has_audio = ~np.isnan(p_aud_full)
        weights = {"audio": 0.5, "symptoms": 0.5}
        p_fused = np.where(
            has_audio,
            (weights["audio"] * np.nan_to_num(p_aud_full) + weights["symptoms"] * p_sym) / (weights["audio"] + weights["symptoms"]),
            p_sym,
        )
    else:
        weights = {"symptoms": 1.0}
        p_fused = p_sym

    val = split == "val"
    threshold = pick_threshold(y[val], p_fused[val], args.sensitivity_min)
    test = split == "test"
    metrics = {
        "validation": binary_metrics(y[val], p_fused[val], threshold),
        "test": binary_metrics(y[test], p_fused[test], threshold),
        "symptoms_only_test": binary_metrics(y[test], p_sym[test], threshold),
        "seed": args.seed,
        "manifest": str(args.manifest),
        "n_rows": len(rows),
    }

    manifest = {
        "version": args.version,
        "is_placeholder": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "thresholds": {"decision": threshold, "t_elevated": threshold, "t_high": args.t_high},
        "fusion_weights": weights,
        "branches": branches,
        "metrics": metrics,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(metrics, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
