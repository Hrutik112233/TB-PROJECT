"""Evaluation metrics with false negatives as a first-class output (SPEC §8.4)."""

from collections import defaultdict

import numpy as np
from sklearn.metrics import brier_score_loss, roc_auc_score


def binary_metrics(y_true, y_score, threshold: float) -> dict:
    y_true = np.asarray(y_true).astype(int)
    y_score = np.asarray(y_score, dtype=float)
    y_pred = (y_score >= threshold).astype(int)

    tp = int(np.sum((y_pred == 1) & (y_true == 1)))
    fn = int(np.sum((y_pred == 0) & (y_true == 1)))
    tn = int(np.sum((y_pred == 0) & (y_true == 0)))
    fp = int(np.sum((y_pred == 1) & (y_true == 0)))

    sensitivity = tp / (tp + fn) if (tp + fn) else float("nan")
    specificity = tn / (tn + fp) if (tn + fp) else float("nan")
    result = {
        "n": int(len(y_true)),
        "n_positive": int(np.sum(y_true == 1)),
        "threshold": threshold,
        "sensitivity": round(sensitivity, 4),
        "specificity": round(specificity, 4),
        "false_negative_rate": round(1 - sensitivity, 4) if tp + fn else float("nan"),
        "false_positives": fp,
        "false_negatives": fn,
        "brier": round(float(brier_score_loss(y_true, y_score)), 4),
    }
    if len(set(y_true.tolist())) == 2:
        result["auroc"] = round(float(roc_auc_score(y_true, y_score)), 4)
    return result


def patients_in_multiple_splits(patient_ids, splits) -> list[str]:
    """Patient-level leakage check: returns patient IDs that appear in more than one split."""
    seen: dict[str, set[str]] = defaultdict(set)
    for pid, split in zip(patient_ids, splits):
        seen[str(pid)].add(str(split))
    return sorted(pid for pid, s in seen.items() if len(s) > 1)
