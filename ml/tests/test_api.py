import base64
import hashlib

import pytest
from fastapi.testclient import TestClient

from helpers import cough_like, wav_bytes
from tbml.api import app

ANSWERS = {"cough_duration_weeks": 4, "fever": False, "night_sweats": True}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _rec(i: int) -> dict:
    data = wav_bytes(cough_like(seed=i))
    return {
        "recording_id": f"rec-{i}",
        "sha256": hashlib.sha256(data).hexdigest(),
        "wav_base64": base64.b64encode(data).decode(),
    }


def _body(client, **overrides):
    version = client.get("/v1/health").json()["model_version"]
    body = {
        "request_id": "req-1",
        "encounter_id": "enc-1",
        "model_version": version,
        "recordings": [_rec(0), _rec(1), _rec(2)],
        "symptoms": {"schema_version": "2026.1", "answers": ANSWERS},
    }
    body.update(overrides)
    return body


def test_health_and_model_info(client):
    assert client.get("/v1/health").json()["status"] == "ok"
    info = client.get("/v1/model").json()
    assert info["is_placeholder"] is True
    assert info["artifact_hash"].startswith("sha256:")


def test_quality_endpoint_returns_checks(client):
    data = wav_bytes(cough_like(seed=5))
    r = client.post("/v1/quality", files={"file": ("a.wav", data, "audio/wav")})
    assert r.status_code == 200
    body = r.json()
    assert body["passed"] is True
    assert body["sha256"] == hashlib.sha256(data).hexdigest()


def test_quality_rejects_corrupt_audio(client):
    r = client.post("/v1/quality", files={"file": ("a.wav", b"junk", "audio/wav")})
    assert r.status_code == 422


def test_predict_returns_contract_fields(client):
    r = client.post("/v1/predict", json=_body(client))
    assert r.status_code == 200, r.text
    body = r.json()
    for key in ("risk_probability", "confidence_band", "confidence_reasons", "factors",
                "model_version", "artifact_hash", "stage_timings_ms", "audio", "symptoms"):
        assert key in body
    assert body["request_id"] == "req-1"


def test_predict_rejects_model_version_mismatch(client):
    r = client.post("/v1/predict", json=_body(client, model_version="9.9.9"))
    assert r.status_code == 409


def test_predict_rejects_hash_mismatch(client):
    body = _body(client)
    body["recordings"][0]["sha256"] = "0" * 64
    assert client.post("/v1/predict", json=body).status_code == 422


def test_predict_rejects_unknown_symptom_key(client):
    body = _body(client)
    body["symptoms"]["answers"]["blood_type"] = "O"
    assert client.post("/v1/predict", json=body).status_code == 422


def test_predict_rejects_wrong_symptom_schema(client):
    body = _body(client)
    body["symptoms"]["schema_version"] = "1999.1"
    assert client.post("/v1/predict", json=body).status_code == 422


def test_predict_rejects_when_no_recording_is_usable(client):
    silent = wav_bytes(__import__("numpy").zeros(6 * 16000, dtype="float32"))
    rec = {
        "recording_id": "silent",
        "sha256": hashlib.sha256(silent).hexdigest(),
        "wav_base64": base64.b64encode(silent).decode(),
    }
    assert client.post("/v1/predict", json=_body(client, recordings=[rec])).status_code == 422
