"""Failure handling in the submit / queue / worker path (SPEC §5.1, §6.1, NFR-3)."""

from app.models import Encounter
from app.services.processing import process_due
from conftest import auth, complete_symptoms, create_encounter, fake_audio, run_worker, set_symptoms, submit, upload


def _ready_encounter(ctx, n=3, bad=()):
    enc = create_encounter(ctx, "hw_a")
    set_symptoms(ctx, enc, complete_symptoms())
    upload(ctx, enc, n=n, bad_indexes=bad)
    return enc


def _encounter_row(ctx, enc_id):
    with ctx.session_factory() as db:
        row = db.get(Encounter, enc_id)
        return {"status": row.status, "attempts": row.attempts, "last_error": row.last_error,
                "next_attempt_at": row.next_attempt_at}


def test_submit_requires_complete_symptoms(ctx):
    enc = create_encounter(ctx, "hw_a")
    upload(ctx, enc, n=3)
    set_symptoms(ctx, enc, {"cough_duration_weeks": 2})
    r = submit(ctx, enc)
    assert r.status_code == 422 and "incomplete" in r.text


def test_submit_requires_three_recordings(ctx):
    enc = _ready_encounter(ctx, n=2)
    assert submit(ctx, enc).status_code == 422


def test_submit_rejects_when_too_few_recordings_pass_quality(ctx):
    enc = _ready_encounter(ctx, n=3, bad=(0, 1))
    r = submit(ctx, enc)
    assert r.status_code == 422
    assert "INSUFFICIENT_USABLE_AUDIO" in r.text


def test_ml_outage_at_submit_queues_then_recovers(ctx):
    ctx.ml.down = True
    enc = _ready_encounter(ctx)  # quality checks also fail to reach the ML service
    assert submit(ctx, enc).status_code == 200
    assert _encounter_row(ctx, enc)["status"] == "submitted"

    run_worker(ctx)  # still down: moves to queued with a retry time
    row = _encounter_row(ctx, enc)
    assert row["status"] == "queued" and row["attempts"] == 1 and row["next_attempt_at"] is not None

    ctx.ml.down = False
    run_worker(ctx)
    assert _encounter_row(ctx, enc)["status"] == "complete"


def test_repeated_outage_ends_in_failed(ctx):
    ctx.ml.down = True
    enc = _ready_encounter(ctx)
    submit(ctx, enc)
    for _ in range(ctx.settings.ml_retry_max + 1):
        run_worker(ctx)
    row = _encounter_row(ctx, enc)
    assert row["status"] == "failed"
    assert row["attempts"] == ctx.settings.ml_retry_max


def test_ml_rejecting_input_fails_immediately(ctx):
    enc = _ready_encounter(ctx)
    submit(ctx, enc)
    ctx.ml.reject_predict = 422
    run_worker(ctx)
    row = _encounter_row(ctx, enc)
    assert row["status"] == "failed" and "rejected" in row["last_error"]


def test_model_version_mismatch_is_retried(ctx):
    enc = _ready_encounter(ctx)
    submit(ctx, enc)
    ctx.ml.model_version_mismatch = True
    run_worker(ctx)
    assert _encounter_row(ctx, enc)["status"] == "queued"


def test_audio_unusable_at_worker_time_returns_encounter_to_draft(ctx):
    ctx.ml.down = True  # quality checks pending at submit time
    enc = _ready_encounter(ctx, n=3, bad=(0, 1))
    assert submit(ctx, enc).status_code == 200
    ctx.ml.down = False
    run_worker(ctx)
    row = _encounter_row(ctx, enc)
    assert row["status"] == "draft" and row["last_error"] == "INSUFFICIENT_USABLE_AUDIO"
    # The health worker re-records: 1 usable + 2 new usable = 3 (5 clips total, the maximum).
    upload(ctx, enc, n=2)
    assert submit(ctx, enc).status_code == 200


def test_processing_is_idempotent_for_completed_encounters(ctx):
    enc = _ready_encounter(ctx)
    submit(ctx, enc)
    run_worker(ctx)
    assert process_due(ctx.session_factory, ctx.ml, ctx.store, ctx.settings) == 0
    assert len(ctx.ml.predict_calls) == 1


def test_locked_after_submission(ctx):
    enc = _ready_encounter(ctx)
    submit(ctx, enc)
    r = set_symptoms(ctx, enc, {"fever": False})
    assert r.status_code == 409
    assert upload(ctx, enc, n=1)[0].status_code == 409
    assert submit(ctx, enc).status_code == 409


def test_fake_audio_helper_is_distinguishable():
    assert b"BADAUDIO" not in fake_audio()
    assert b"BADAUDIO" in fake_audio(bad=True)


def test_clinician_can_view_draft_encounter_at_own_site(ctx):
    enc = _ready_encounter(ctx)
    r = ctx.client.get(f"/api/v1/encounters/{enc}", headers=auth(ctx, "clin_a"))
    assert r.status_code == 200
