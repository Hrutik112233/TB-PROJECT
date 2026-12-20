"""End-to-end happy path through the API (SPEC §7.1 - §7.3)."""

from sqlalchemy import select

from app.models import AuditLog
from conftest import auth, complete_symptoms, create_encounter, run_worker, set_symptoms, submit, upload


def test_full_screening_flow_produces_result_and_audit_trail(ctx):
    enc = create_encounter(ctx, "hw_a")

    r = set_symptoms(ctx, enc, complete_symptoms(high=True))
    assert r.status_code == 200 and r.json()["complete"] is True

    uploads = upload(ctx, enc, n=3, source="browser")
    assert all(r.status_code == 201 for r in uploads)
    assert all(r.json()["quality_status"] == "passed" for r in uploads)

    r = submit(ctx, enc)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "submitted"

    assert run_worker(ctx) == 1

    detail = ctx.client.get(f"/api/v1/encounters/{enc}", headers=auth(ctx, "hw_a")).json()
    assert detail["status"] == "complete"
    result = detail["result"]
    assert result["risk_category"] == "HIGH"
    assert result["recommendation"] == "REFER_CONFIRMATORY"
    assert "does not diagnose" in result["disclaimer"]
    assert result["model"]["version"] == "1.0.0-test"
    assert result["factors"], "results must carry contributing factors (NFR-7)"

    # A referral is recommended automatically (SPEC §7.1 step 8).
    assert detail["referral"]["status"] == "recommended"

    actions = {row.action for row in _audit(ctx)}
    assert {"encounter.create", "recording.upload", "encounter.submit", "result.create"} <= actions


def test_health_worker_marks_referral_with_test_type(ctx):
    enc = _completed_encounter(ctx)
    r = ctx.client.post(f"/api/v1/encounters/{enc}/referrals", headers=auth(ctx, "hw_a"),
                        json={"status": "referred", "test_type": "genexpert"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "referred" and body["test_type"] == "genexpert"
    assert body["referred_at"] is not None
    assert any(row.action == "referral.update" for row in _audit(ctx))


def test_referral_requires_test_type_and_valid_transitions(ctx):
    enc = _completed_encounter(ctx)
    r = ctx.client.post(f"/api/v1/encounters/{enc}/referrals", headers=auth(ctx, "hw_a"),
                        json={"status": "referred"})
    assert r.status_code == 422

    ctx.client.post(f"/api/v1/encounters/{enc}/referrals", headers=auth(ctx, "hw_a"),
                    json={"status": "referred", "test_type": "chest_xray"})
    r = ctx.client.post(f"/api/v1/encounters/{enc}/referrals", headers=auth(ctx, "hw_a"),
                        json={"status": "declined"})
    assert r.status_code == 409  # referred cannot go back to declined


def test_clinician_override_with_note_creates_referral(ctx):
    enc = _completed_encounter(ctx, high=False)  # model says NO_REFERRAL

    r =ctx.client.post(f"/api/v1/encounters/{enc}/reviews", headers=auth(ctx, "clin_a"),
                        json={"decision": "OVERRIDE", "new_recommendation": "REFER_CONFIRMATORY",
                              "note": "Persistent cough, referring despite low score."})
    assert r.status_code == 201, r.text

    detail = ctx.client.get(f"/api/v1/encounters/{enc}", headers=auth(ctx, "clin_a")).json()
    assert detail["review"]["original_recommendation"] == "NO_REFERRAL"
    assert detail["review"]["new_recommendation"] == "REFER_CONFIRMATORY"
    latest = ctx.client.get(f"/api/v1/encounters/{enc}/result", headers=auth(ctx, "clin_a")).json()
    assert latest["recommendation"] == "NO_REFERRAL"  # model output is never edited
    assert latest["effective_recommendation"] == "REFER_CONFIRMATORY"


def test_override_without_note_is_rejected(ctx):
    enc = _completed_encounter(ctx)
    r = ctx.client.post(f"/api/v1/encounters/{enc}/reviews", headers=auth(ctx, "clin_a"),
                        json={"decision": "OVERRIDE", "new_recommendation": "NO_REFERRAL"})
    assert r.status_code == 422


def test_confirm_records_review_without_changing_recommendation(ctx):
    enc = _completed_encounter(ctx)
    r = ctx.client.post(f"/api/v1/encounters/{enc}/reviews", headers=auth(ctx, "clin_a"),
                        json={"decision": "CONFIRM"})
    assert r.status_code == 201
    assert r.json()["new_recommendation"] == "REFER_CONFIRMATORY"


def test_dashboard_reports_site_aggregates(ctx):
    enc = _completed_encounter(ctx)
    body = ctx.client.get("/api/v1/dashboard", headers=auth(ctx, "admin_a")).json()
    assert body["encounters_complete"] == 1
    assert body["referral_rate"] == 0.0  # recommended is not yet referred (SPEC §9.3)

    ctx.client.post(f"/api/v1/encounters/{enc}/referrals", headers=auth(ctx, "hw_a"),
                    json={"status": "referred", "test_type": "genexpert"})
    body = ctx.client.get("/api/v1/dashboard", headers=auth(ctx, "admin_a")).json()
    assert body["referral_rate"] == 1.0
    assert body["flagged_uncertain_rate"] == 0.0
    assert body["scope"] == "site"
    assert ctx.client.get("/api/v1/dashboard", headers=auth(ctx, "admin_b")).json()["encounters_created"] == 0


def test_aggregate_export_is_csv_without_identifiers_and_is_audited(ctx):
    enc = _completed_encounter(ctx)
    r = ctx.client.get("/api/v1/exports/aggregate.csv", headers=auth(ctx, "researcher"))
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "patient" not in r.text.lower() and enc not in r.text
    assert "SITE-A" in r.text
    assert any(row.action == "export.create" for row in _audit(ctx))


def _completed_encounter(ctx, high: bool = True) -> str:
    enc = create_encounter(ctx, "hw_a")
    set_symptoms(ctx, enc, complete_symptoms(high=high))
    upload(ctx, enc, n=3)
    assert submit(ctx, enc).status_code == 200
    run_worker(ctx)
    assert ctx.client.get(f"/api/v1/encounters/{enc}", headers=auth(ctx, "hw_a")).json()["status"] == "complete"
    return enc


def _audit(ctx):
    with ctx.session_factory() as db:
        return list(db.scalars(select(AuditLog)).all())
