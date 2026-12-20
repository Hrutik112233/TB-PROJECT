"""Model artifact loading and logistic-regression branch scoring."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass
class LogisticBranch:
    feature_names: list[str]
    mean: np.ndarray
    scale: np.ndarray
    coef: np.ndarray
    intercept: float

    @classmethod
    def from_spec(cls, spec: dict) -> "LogisticBranch":
        return cls(
            feature_names=list(spec["feature_names"]),
            mean=np.array(spec["mean"], dtype=float),
            scale=np.array(spec["scale"], dtype=float),
            coef=np.array(spec["coef"], dtype=float),
            intercept=float(spec["intercept"]),
        )

    def score(self, x: np.ndarray) -> tuple[float, np.ndarray]:
        """Return (probability, per-feature contributions to the logit)."""
        z = (x - self.mean) / self.scale
        contributions = self.coef * z
        logit = self.intercept + contributions.sum()
        return float(1 / (1 + np.exp(-logit))), contributions


@dataclass
class Model:
    version: str
    is_placeholder: bool
    artifact_hash: str
    thresholds: dict
    fusion_weights: dict
    branches: dict[str, LogisticBranch]
    metrics: dict

    @classmethod
    def load(cls, directory: str | Path) -> "Model":
        directory = Path(directory)
        raw = (directory / "manifest.json").read_bytes()
        manifest = json.loads(raw)
        return cls(
            version=manifest["version"],
            is_placeholder=bool(manifest.get("is_placeholder", False)),
            artifact_hash="sha256:" + hashlib.sha256(raw).hexdigest(),
            thresholds=manifest["thresholds"],
            fusion_weights=manifest["fusion_weights"],
            branches={name: LogisticBranch.from_spec(s) for name, s in manifest["branches"].items()},
            metrics=manifest.get("metrics", {}),
        )

    def describe(self) -> dict:
        return {
            "version": self.version,
            "is_placeholder": self.is_placeholder,
            "artifact_hash": self.artifact_hash,
            "thresholds": self.thresholds,
            "fusion_weights": self.fusion_weights,
            "branches": sorted(self.branches),
            "metrics": self.metrics,
        }
