"""HTTP interface of the ML inference service (internal network only, SPEC §8)."""

import base64
import hashlib
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, UploadFile
from pydantic import BaseModel, Field

from . import audio, symptoms
from .config import load_config
from .model import Model
from .pipeline import NoUsableAudioError, run_prediction

DEFAULT_MODEL_DIR = Path(__file__).resolve().parent.parent / "models" / "dev-placeholder"


class RecordingIn(BaseModel):
    recording_id: str
    sha256: str
    wav_base64: str


class SymptomsIn(BaseModel):
    schema_version: str
    answers: dict[str, Any]


class PredictIn(BaseModel):
    request_id: str
    encounter_id: str
    model_version: str
    recordings: list[RecordingIn] = Field(min_length=1, max_length=5)
    symptoms: SymptomsIn


@asynccontextmanager
async def lifespan(app: FastAPI):
    model_dir = os.environ.get("ML_MODEL_DIR", str(DEFAULT_MODEL_DIR))
    app.state.model = Model.load(model_dir)
    app.state.cfg = load_config()
    yield


app = FastAPI(title="TB screening ML inference", version="0.1.0", lifespan=lifespan)


@app.get("/v1/health")
def health():
    return {"status": "ok", "model_version": app.state.model.version}


@app.get("/v1/model")
def model_info():
    return app.state.model.describe()


@app.post("/v1/quality")
async def quality(file: UploadFile):
    cfg = app.state.cfg
    data = await file.read()
    if len(data) > cfg["audio"]["max_upload_bytes"]:
        raise HTTPException(413, "audio file too large")
    try:
        analysis = audio.analyse_recording(data, cfg)
    except audio.AudioDecodeError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"sha256": hashlib.sha256(data).hexdigest(), **analysis.quality.as_dict()}


@app.post("/v1/predict")
def predict(body: PredictIn):
    cfg = app.state.cfg
    model: Model = app.state.model

    if body.model_version != model.version:
        raise HTTPException(409, f"model version mismatch: loaded {model.version}")
    if body.symptoms.schema_version != cfg["symptoms"]["schema_version"]:
        raise HTTPException(422, "symptom schema version mismatch")

    decoded: list[bytes] = []
    for rec in body.recordings:
        try:
            data = base64.b64decode(rec.wav_base64, validate=True)
        except ValueError as exc:
            raise HTTPException(422, f"recording {rec.recording_id}: invalid base64") from exc
        if len(data) > cfg["audio"]["max_upload_bytes"]:
            raise HTTPException(413, f"recording {rec.recording_id}: too large")
        if hashlib.sha256(data).hexdigest() != rec.sha256:
            raise HTTPException(422, f"recording {rec.recording_id}: hash mismatch")
        decoded.append(data)

    try:
        symptoms.validate_answers(body.symptoms.answers, cfg["symptoms"])
        result = run_prediction(model, cfg, decoded, body.symptoms.answers)
    except symptoms.SymptomValidationError as exc:
        raise HTTPException(422, str(exc)) from exc
    except audio.AudioDecodeError as exc:
        raise HTTPException(422, str(exc)) from exc
    except NoUsableAudioError as exc:
        raise HTTPException(422, str(exc)) from exc

    return {
        "request_id": body.request_id,
        "model_version": model.version,
        "artifact_hash": model.artifact_hash,
        **result,
    }
