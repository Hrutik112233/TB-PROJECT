import csv
import json

from training import train

FIELDS = ["patient_id", "split", "label", "audio_path", "cough_duration_weeks", "fever", "fever_duration_days",
          "night_sweats", "weight_loss", "chest_pain", "fatigue"]


def _write_manifest(path, rows):
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            base = {k: "" for k in FIELDS}
            base.update(r)
            w.writerow(base)


def _synthetic_rows(n_patients=60):
    rows = []
    for i in range(n_patients):
        label = i % 2
        split = "train" if i < 30 else ("val" if i < 45 else "test")
        rows.append({
            "patient_id": f"P{i:03d}",
            "split": split,
            "label": label,
            "cough_duration_weeks": 6 if label else 1,
            "fever": "yes" if label else "no",
            "fever_duration_days": 10 if label else "",
            "night_sweats": "yes" if label else "no",
            "weight_loss": "yes" if label else "no",
            "chest_pain": "no",
            "fatigue": "yes" if label else "no",
        })
    return rows


def test_training_writes_artifact_and_metrics(tmp_path):
    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, _synthetic_rows())
    out = tmp_path / "candidate"
    code = train.main([
        "--manifest", str(manifest), "--out", str(out), "--version", "0.1.0-test",
        "--sensitivity-min", "0.9", "--t-high", "0.7",
    ])
    assert code == 0
    written = json.loads((out / "manifest.json").read_text())
    assert written["is_placeholder"] is False
    assert "symptoms" in written["branches"]
    assert written["metrics"]["test"]["n"] == 15
    assert "false_negative_rate" in written["metrics"]["test"]


def test_training_refuses_patient_leakage(tmp_path):
    rows = _synthetic_rows()
    rows.append({"patient_id": "P000", "split": "test", "label": 0, "cough_duration_weeks": 1,
                 "fever": "no", "night_sweats": "no", "weight_loss": "no", "chest_pain": "no", "fatigue": "no"})
    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, rows)
    code = train.main([
        "--manifest", str(manifest), "--out", str(tmp_path / "c"), "--version", "x",
        "--sensitivity-min", "0.9", "--t-high", "0.7",
    ])
    assert code == 2
    assert not (tmp_path / "c" / "manifest.json").exists()
