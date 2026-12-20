from dataclasses import dataclass, field
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import constants as C
from app.config import Settings
from app.main import create_app
from app.models import Site, User
from app.security import hash_password
from app.services.ml_client import MLRejected, MLUnavailable

PASSWORD = "correct-horse-battery"
BAD_MARKER = b"BADAUDIO"


def fake_audio(seed: int = 0, bad: bool = False) -> bytes:
    """Opaque bytes. FakeML decides pass/fail from the marker, not from real audio."""
    body = bytes([(seed + i) % 256 for i in range(2048)])
    return b"RIFF" + (BAD_MARKER if bad else b"GOODAUDIO") + body


@dataclass
class FakeML:
    """Stands in for the ML service. Same interface as app.services.ml_client.MLClient."""

    version: str = "1.0.0-test"
    artifact_hash: str = "sha256:testmodel"
    down: bool = False
    reject_predict: int | None = None
    model_version_mismatch: bool = False
    predict_calls: list = field(default_factory=list)

    thresholds: dict = field(default_factory=lambda: {"decision": 0.35, "t_elevated": 0.35, "t_high": 0.6})

    def _check_down(self):
        if self.down:
            raise MLUnavailable("simulated outage")

    def model_info(self) -> dict:
        self._check_down()
        return {
            "version": self.version,
            "artifact_hash": self.artifact_hash,
            "is_placeholder": False,
            "thresholds": self.thresholds,
            "fusion_weights": {"audio": 0.5, "symptoms": 0.5},
            "metrics": {},
        }

    def quality(self, data: bytes, filename: str) -> dict:
        self._check_down()
        passed = BAD_MARKER not in data[:64]
        return {
            "sha256": "x",
            "duration_s": 6.0,
            "silence_ratio": 0.1,
            "clipping_ratio": 0.0,
            "noise_floor_db": -60.0,
            "segments_detected": 3 if passed else 0,
            "passed": passed,
            "reasons": [] if passed else ["NO_COUGH_DETECTED"],
        }

    def predict(self, payload: dict) -> dict:
        self._check_down()
        self.predict_calls.append(payload)
        if self.model_version_mismatch:
            raise MLRejected(409, "model version mismatch")
        if self.reject_predict:
            raise MLRejected(self.reject_predict, "rejected by test")
        answers = payload["symptoms"]["answers"]
        high = (answers.get("cough_duration_weeks") or 0) >= 3 and bool(answers.get("night_sweats"))
        prob = 0.8 if high else 0.1
        return {
            "request_id": payload["request_id"],
            "model_version": self.version,
            "artifact_hash": self.artifact_hash,
            "risk_probability": prob,
            "audio": {"probability": prob, "segments_used": 6, "recordings_usable": len(payload["recordings"])},
            "symptoms": {"probability": prob},
            "confidence_band": "HIGH",
            "confidence_reasons": [],
            "factors": [{
                "source": "symptoms", "feature": "night_sweats", "label": "Night sweats",
                "direction": "increases_risk", "strength": "strong", "value": "yes",
            }],
            "stage_timings_ms": {"audio": 5, "symptom_model": 1},
        }


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        storage_dir=str(tmp_path / "objects"),
        jwt_secret="test-secret-test-secret-test-secret-32",
        worker_enabled=False,
        ml_retry_max=3,
        ml_retry_base_s=0.0,
        ml_retry_cap_s=0.0,
        lockout_attempts=5,
        lockout_minutes=15,
    )


@pytest.fixture
def ctx(settings):
    ml = FakeML()
    app = create_app(settings, ml=ml)
    client = TestClient(app)
    session_factory = app.state.session_factory

    with session_factory() as db:
        site_a = Site(code="SITE-A", name="Site A", patient_id_pattern=r"A-[0-9]{4}")
        site_b = Site(code="SITE-B", name="Site B")
        db.add_all([site_a, site_b])
        db.flush()
        users = {
            "hw_a": User(email="hw.a@test.org", role=C.HEALTH_WORKER, site_id=site_a.id),
            "hw_a2": User(email="hw.a2@test.org", role=C.HEALTH_WORKER, site_id=site_a.id),
            "clin_a": User(email="clin.a@test.org", role=C.CLINICIAN, site_id=site_a.id),
            "admin_a": User(email="admin.a@test.org", role=C.ADMIN, site_id=site_a.id),
            "hw_b": User(email="hw.b@test.org", role=C.HEALTH_WORKER, site_id=site_b.id),
            "admin_b": User(email="admin.b@test.org", role=C.ADMIN, site_id=site_b.id),
            "researcher": User(email="res@test.org", role=C.RESEARCHER, site_id=None),
        }
        for u in users.values():
            u.password_hash = hash_password(PASSWORD)
        db.add_all(users.values())
        db.commit()
        ids = {k: u.id for k, u in users.items()}
        emails = {k: u.email for k, u in users.items()}
        site_ids = {"A": site_a.id, "B": site_b.id}

    tokens: dict[str, str] = {}

    def login(key: str) -> str:
        r = client.post("/api/v1/auth/login", json={"email": emails[key], "password": PASSWORD})
        assert r.status_code == 200, r.text
        tokens[key] = r.json()["access_token"]
        return tokens[key]

    return SimpleNamespace(
        app=app, client=client, ml=ml, settings=settings, session_factory=session_factory,
        store=app.state.store, ids=ids, site_ids=site_ids, tokens=tokens, login=login,
    )


def auth(ctx, key: str) -> dict:
    if key not in ctx.tokens:
        ctx.login(key)  # logged in on first use: argon2 hashing is slow
    return {"Authorization": f"Bearer {ctx.tokens[key]}"}


def create_encounter(ctx, key="hw_a", patient="A-0001", age=40, sex="female") -> str:
    r = ctx.client.post("/api/v1/encounters", headers=auth(ctx, key),
                        json={"patient_pseudo_id": patient, "age_years": age, "sex": sex})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def complete_symptoms(high: bool = True) -> dict:
    return {
        "cough_duration_weeks": 6 if high else 1,
        "fever": True,
        "fever_duration_days": 10,
        "night_sweats": high,
        "weight_loss": False,
        "chest_pain": False,
        "fatigue": True,
    }


def upload(ctx, encounter_id: str, key="hw_a", n=3, bad_indexes=(), source="browser"):
    responses = []
    for i in range(n):
        data = fake_audio(seed=i, bad=i in bad_indexes)
        r = ctx.client.post(
            f"/api/v1/encounters/{encounter_id}/recordings",
            headers=auth(ctx, key),
            files={"file": (f"cough-{i}.wav", data, "audio/wav")},
            data={"source": source},
        )
        responses.append(r)
    return responses


def submit(ctx, encounter_id: str, key="hw_a"):
    return ctx.client.post(f"/api/v1/encounters/{encounter_id}/submit", headers=auth(ctx, key))


def run_worker(ctx):
    from app.services.processing import process_due
    return process_due(ctx.session_factory, ctx.ml, ctx.store, ctx.settings)


def set_symptoms(ctx, encounter_id: str, answers: dict, key="hw_a"):
    return ctx.client.put(f"/api/v1/encounters/{encounter_id}/symptoms", headers=auth(ctx, key),
                          json={"answers": answers})
