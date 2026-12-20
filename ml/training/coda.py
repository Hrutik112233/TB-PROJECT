"""Convert a CODA TB DREAM-style download into the manifest that training/train.py reads.

The real column names come from the dataset's data dictionary, which is only visible after
access is granted on Synapse. So the mapping from dataset columns to our symptom keys is a
JSON file you fill in (see config/coda_mapping.example.json), not something guessed here.

Usage (from ml/):
    python -m training.coda --metadata path/to/metadata.csv --audio-dir path/to/wavs \
        --mapping config/coda_mapping.json --out data/manifest.csv
"""

import argparse
import csv
import json
import random
from collections import defaultdict
from pathlib import Path

from tbml.config import load_config

YES = {"1", "true", "yes", "y", "positive"}
NO = {"0", "false", "no", "n", "negative"}
REQUIRED_MAPPING_KEYS = {"patient_id", "label"}


def _bool_cell(value: str):
    v = (value or "").strip().lower()
    if v in YES:
        return "yes"
    if v in NO:
        return "no"
    return ""  # unknown: left blank so the encoder marks it as unknown, never as false


def _label(value: str) -> int | None:
    """TB reference label. Only clear positives and negatives are used."""
    v = (value or "").strip().lower()
    if v in YES:
        return 1
    if v in NO:
        return 0
    return None


def assign_splits(patient_ids: list[str], seed: int, val_frac: float = 0.15, test_frac: float = 0.2) -> dict[str, str]:
    """Patient-level split, deterministic for a given seed. Used when the dataset has no split column."""
    unique = sorted(set(patient_ids))
    random.Random(seed).shuffle(unique)
    n = len(unique)
    n_test = round(n * test_frac)
    n_val = round(n * val_frac)
    split = {}
    for i, pid in enumerate(unique):
        split[pid] = "test" if i < n_test else ("val" if i < n_test + n_val else "train")
    return split


def build_manifest(metadata_path: Path, audio_dir: Path | None, mapping: dict, out_path: Path, seed: int = 42) -> dict:
    missing = REQUIRED_MAPPING_KEYS - set(mapping.get("columns", {}))
    if missing:
        raise ValueError(f"mapping is missing required keys: {sorted(missing)}")
    cfg = load_config()
    symptom_keys = [f["key"] for f in cfg["symptoms"]["fields"]]
    column_map: dict = mapping["columns"]

    with metadata_path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise ValueError("metadata file has no rows")

    kept, dropped = [], defaultdict(int)
    for raw in rows:
        label = _label(raw.get(column_map["label"], ""))
        if label is None:
            dropped["unclear_label"] += 1
            continue
        kept.append((raw, label))

    audio_by_patient: dict[str, list[str]] = defaultdict(list)
    if audio_dir and mapping.get("audio_column"):
        for raw, _ in kept:
            pid = raw[column_map["patient_id"]]
            wav = raw.get(mapping["audio_column"], "").strip()
            if wav:
                path = audio_dir / wav
                if path.exists():
                    audio_by_patient[pid].append(str(path))
                else:
                    dropped["missing_audio_file"] += 1

    provided_split = column_map.get("split")
    patient_ids = [raw[column_map["patient_id"]] for raw, _ in kept]
    generated = assign_splits(patient_ids, seed) if not provided_split else {}

    out_rows = []
    for raw, label in kept:
        pid = raw[column_map["patient_id"]]
        row = {
            "patient_id": pid,
            "split": raw[provided_split] if provided_split else generated[pid],
            "label": label,
            "audio_path": ";".join(audio_by_patient.get(pid, [])),
        }
        for key in symptom_keys:
            source_col = column_map.get(key)
            if source_col is None:
                row[key] = ""
                continue
            field = next(f for f in cfg["symptoms"]["fields"] if f["key"] == key)
            raw_value = raw.get(source_col, "")
            row[key] = _bool_cell(raw_value) if field["kind"] == "bool" else raw_value.strip()
        out_rows.append(row)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["patient_id", "split", "label", "audio_path", *symptom_keys]
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(out_rows)

    return {"rows": len(out_rows), "dropped": dict(dropped), "out": str(out_path)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--metadata", required=True, type=Path)
    ap.add_argument("--audio-dir", type=Path, default=None)
    ap.add_argument("--mapping", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args(argv)
    mapping = json.loads(args.mapping.read_text(encoding="utf-8"))
    summary = build_manifest(args.metadata, args.audio_dir, mapping, args.out, args.seed)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
