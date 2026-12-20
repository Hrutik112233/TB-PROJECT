"""Recording rules, audio access, user administration, model activation, retention."""

from datetime import timedelta

from sqlalchemy import select

from app.db import utcnow
from app.models import AuditLog, ModelVersion, Recording
from app.services.retention import purge_expired_audio
from conftest import auth, complete_symptoms, create_encounter, fake_audio, run_worker, set_symptoms, submit, upload


def test_upload_rejects_unsupported_extension(ctx):
    enc = create_encounter(ctx, "hw_a")
    r = ctx.client.post(f"/api/v1/encounters/{enc}/recordings", headers=auth(ctx, "hw_a"),
                        files={"file": ("cough.exe", fake_audio(), "application/octet-stream")})
    assert r.status_code == 422


def test_upload_rejects_empty_file(ctx):
    enc = create_encounter(ctx, "hw_a")
    r = ctx.client.post(f"/api/v1/encounters/{enc}/recordings", headers=auth(ctx, "hw_a"),
                        files={"file": ("cough.wav", b"", "audio/wav")})
    assert r.status_code == 422


def test_maximum_five_recordings_per_encounter(ctx):
    enc = create_encounter(ctx, "hw_a")
    results = upload(ctx, enc, n=6)
    assert [r.status_code for r in results[:5]] == [201] * 5
    assert results[5].status_code == 409


def test_each_recording_gets_its_own_stored_object(ctx):
    """Regression: object keys were once built before the row ID existed, so every clip
    was written to the same '.../None.wav' file and overwrote the others."""
    enc = create_encounter(ctx, "hw_a")
    upload(ctx, enc, n=3)
    with ctx.session_factory() as db:
        keys = [r.object_key for r in db.scalars(select(Recording)).all()]
    assert len(keys) == len(set(keys)) == 3
    assert all("None" not in k for k in keys)
    contents = {ctx.store.get(k) for k in keys}
    assert contents == {fake_audio(seed=i) for i in range(3)}


def test_failed_quality_recording_is_kept_and_reported(ctx):
    enc = create_encounter(ctx, "hw_a")
    r = upload(ctx, enc, n=1, bad_indexes=(0,))[0]
    assert r.status_code == 201
    body = r.json()
    assert body["quality_status"] == "failed" and body["quality"]["passed"] is False


def test_recording_removal_only_while_draft(ctx):
    enc = create_encounter(ctx, "hw_a")
    rec_id = upload(ctx, enc, n=1)[0].json()["id"]
    assert ctx.client.delete(f"/api/v1/recordings/{rec_id}", headers=auth(ctx, "hw_a")).status_code == 204
    assert ctx.client.delete(f"/api/v1/recordings/{rec_id}", headers=auth(ctx, "hw_a")).status_code == 404


def test_audio_playback_returns_bytes_and_is_audited(ctx):
    enc = create_encounter(ctx, "hw_a")
    rec_id = upload(ctx, enc, n=1)[0].json()["id"]
    r = ctx.client.get(f"/api/v1/recordings/{rec_id}/audio", headers=auth(ctx, "clin_a"))
    assert r.status_code == 200
    assert r.content == fake_audio(seed=0)
    assert r.headers["cache-control"] == "private, no-store"
    with ctx.session_factory() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "recording.play")) is not None


def test_audio_is_stored_outside_public_paths(ctx):
    enc = create_encounter(ctx, "hw_a")
    upload(ctx, enc, n=1)
    with ctx.session_factory() as db:
        rec = db.scalar(select(Recording))
        assert rec.object_key.startswith(f"encounters/{enc}/")
        assert "http" not in rec.object_key


def test_admin_creates_user_in_own_site_and_cannot_see_other_site(ctx):
    r = ctx.client.post("/api/v1/users", headers=auth(ctx, "admin_a"), json={
        "email": "new.hw@test.org", "password": "another-long-password", "role": "health_worker",
    })
    assert r.status_code == 201
    listing = ctx.client.get("/api/v1/users", headers=auth(ctx, "admin_a")).json()
    emails = {u["email"] for u in listing}
    assert "new.hw@test.org" in emails and "hw.b@test.org" not in emails


def test_admin_cannot_deactivate_self_and_changes_are_audited(ctx):
    me = ctx.ids["admin_a"]
    assert ctx.client.patch(f"/api/v1/users/{me}", headers=auth(ctx, "admin_a"),
                            json={"active": False}).status_code == 400
    r = ctx.client.patch(f"/api/v1/users/{ctx.ids['hw_a2']}", headers=auth(ctx, "admin_a"),
                         json={"active": False})
    assert r.status_code == 200 and r.json()["active"] is False
    with ctx.session_factory() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "user.update")) is not None


def test_model_activation_requires_matching_artifact_loaded_in_ml(ctx):
    with ctx.session_factory() as db:
        db.add(ModelVersion(version="2.0.0", artifact_hash="sha256:other", config_snapshot={}, status="candidate"))
        db.commit()
        other_id = db.scalar(select(ModelVersion.id).where(ModelVersion.version == "2.0.0"))
    r = ctx.client.post(f"/api/v1/models/{other_id}/activate", headers=auth(ctx, "admin_a"))
    assert r.status_code == 409


def test_model_list_visible_to_researcher_not_health_worker(ctx):
    assert ctx.client.get("/api/v1/models", headers=auth(ctx, "researcher")).status_code == 200
    assert ctx.client.get("/api/v1/models", headers=auth(ctx, "hw_a")).status_code == 403


def test_audit_log_is_scoped_for_admin(ctx):
    enc = create_encounter(ctx, "hw_a")
    set_symptoms(ctx, enc, complete_symptoms())
    upload(ctx, enc, n=3)
    submit(ctx, enc)
    run_worker(ctx)
    site_a = ctx.client.get("/api/v1/audit", headers=auth(ctx, "admin_a")).json()["items"]
    assert site_a and all(item["site_id"] == ctx.site_ids["A"] for item in site_a if item["site_id"])
    assert ctx.client.get("/api/v1/audit", headers=auth(ctx, "hw_a")).status_code == 403


def test_retention_purges_old_audio_and_keeps_metadata(ctx):
    enc = create_encounter(ctx, "hw_a")
    upload(ctx, enc, n=1)
    with ctx.session_factory() as db:
        rec = db.scalar(select(Recording))
        rec.created_at = utcnow() - timedelta(days=400)
        db.commit()
    with ctx.session_factory() as db:
        assert purge_expired_audio(db, ctx.store, retention_days=365) == 1
    with ctx.session_factory() as db:
        rec = db.scalar(select(Recording))
        assert rec.purged_at is not None
        assert db.scalar(select(AuditLog).where(AuditLog.action == "retention.purge")) is not None


def test_oversized_upload_is_rejected(ctx, settings):
    enc = create_encounter(ctx, "hw_a")
    too_big = b"RIFF" + b"\x00" * (settings.audio_max_mb * 1024 * 1024)
    r = ctx.client.post(f"/api/v1/encounters/{enc}/recordings", headers=auth(ctx, "hw_a"),
                        files={"file": ("big.wav", too_big, "audio/wav")})
    assert r.status_code == 413
