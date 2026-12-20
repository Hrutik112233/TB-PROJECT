import csv
import json

from training import train
from training.coda import assign_splits, build_manifest

MAPPING = {
    "audio_column": "wav",
    "columns": {
        "patient_id": "pid",
        "label": "tb",
        "cough_duration_weeks": "cough_wk",
        "fever": "fever",
        "fever_duration_days": None,
        "night_sweats": "sweats",
        "weight_loss": "wl",
        "chest_pain": "cp",
        "fatigue": "fat",
    },
}


def _metadata(path, n=60):
    fields = ["pid", "tb", "cough_wk", "fever", "sweats", "wl", "cp", "fat", "wav"]
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for i in range(n):
            label = i % 2
            w.writerow({
                "pid": f"P{i:03d}", "tb": "positive" if label else "negative",
                "cough_wk": 6 if label else 1, "fever": "1" if label else "0",
                "sweats": "yes" if label else "no", "wl": "", "cp": "0", "fat": "1" if label else "0",
                "wav": f"P{i:03d}.wav",
            })


def test_splits_are_patient_level_and_deterministic():
    ids = [f"P{i}" for i in range(50)]
    a = assign_splits(ids, seed=1)
    assert a == assign_splits(ids, seed=1)
    assert set(a.values()) == {"train", "val", "test"}


def test_manifest_feeds_training_end_to_end(tmp_path):
    meta = tmp_path / "meta.csv"
    _metadata(meta)
    audio = tmp_path / "wavs"
    audio.mkdir()
    for i in range(60):
        (audio / f"P{i:03d}.wav").write_bytes(b"not used by symptom-only training")
    out = tmp_path / "manifest.csv"

    summary = build_manifest(meta, None, MAPPING, out)
    assert summary["rows"] == 60

    rows = list(csv.DictReader(out.open(encoding="utf-8")))
    assert rows[0]["fever_duration_days"] == ""  # unmapped symptom becomes unknown, not false
    assert {r["label"] for r in rows} == {"0", "1"}

    code = train.main([
        "--manifest", str(out), "--out", str(tmp_path / "candidate"), "--version", "0.2.0-coda-test",
        "--sensitivity-min", "0.5", "--t-high", "0.7",
    ])
    assert code == 0
    written = json.loads((tmp_path / "candidate" / "manifest.json").read_text())
    assert written["is_placeholder"] is False


def test_rows_with_unclear_labels_are_dropped(tmp_path):
    meta = tmp_path / "meta.csv"
    meta.write_text("pid,tb,cough_wk,fever,sweats,wl,cp,fat,wav\nP1,unknown,1,0,0,0,0,0,a.wav\nP2,1,6,1,1,0,0,1,b.wav\n", encoding="utf-8")
    summary = build_manifest(meta, None, MAPPING, tmp_path / "m.csv")
    assert summary["rows"] == 1 and summary["dropped"] == {"unclear_label": 1}


def test_mapping_without_required_keys_is_rejected(tmp_path):
    import pytest
    meta = tmp_path / "meta.csv"
    _metadata(meta, n=4)
    with pytest.raises(ValueError):
        build_manifest(meta, None, {"columns": {}}, tmp_path / "m.csv")
