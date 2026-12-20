from conftest import auth, complete_symptoms, create_encounter, run_worker, set_symptoms, submit, upload


def test_health_worker_cannot_list_users(ctx):
    assert ctx.client.get("/api/v1/users", headers=auth(ctx, "hw_a")).status_code == 403


def test_clinician_cannot_create_encounters(ctx):
    r = ctx.client.post("/api/v1/encounters", headers=auth(ctx, "clin_a"),
                        json={"patient_pseudo_id": "A-0001", "age_years": 30, "sex": "male"})
    assert r.status_code == 403


def test_health_worker_sees_only_own_encounters(ctx):
    enc = create_encounter(ctx, "hw_a")
    other = ctx.client.get(f"/api/v1/encounters/{enc}", headers=auth(ctx, "hw_a2"))
    assert other.status_code == 404  # out of scope looks like not found


def test_cross_site_admin_cannot_see_encounter(ctx):
    enc = create_encounter(ctx, "hw_a")
    assert ctx.client.get(f"/api/v1/encounters/{enc}", headers=auth(ctx, "admin_b")).status_code == 404


def test_clinician_sees_all_site_encounters_but_not_other_sites(ctx):
    enc = create_encounter(ctx, "hw_a")
    assert ctx.client.get(f"/api/v1/encounters/{enc}", headers=auth(ctx, "clin_a")).status_code == 200
    create_encounter(ctx, "hw_b", patient="B-0001")
    listing = ctx.client.get("/api/v1/encounters", headers=auth(ctx, "clin_a")).json()["items"]
    assert all(item["site_id"] == ctx.site_ids["A"] for item in listing)


def test_admin_detail_is_metadata_only(ctx):
    enc = create_encounter(ctx, "hw_a")
    set_symptoms(ctx, enc, complete_symptoms())
    upload(ctx, enc)
    submit(ctx, enc)
    run_worker(ctx)

    detail = ctx.client.get(f"/api/v1/encounters/{enc}", headers=auth(ctx, "admin_a")).json()
    assert "symptoms" not in detail and "result" not in detail and "recordings" not in detail


def test_researcher_list_is_deidentified(ctx):
    create_encounter(ctx, "hw_a", patient="A-0001", age=57, sex="male")
    items = ctx.client.get("/api/v1/encounters", headers=auth(ctx, "researcher")).json()["items"]
    assert items, "researcher should see encounters"
    for item in items:
        assert "patient_pseudo_id" not in item and "age_years" not in item and "id" not in item
        assert "sex" not in item


def test_researcher_cannot_open_encounter_detail(ctx):
    enc = create_encounter(ctx, "hw_a")
    # 404, not 403: researchers are outside every encounter's scope, so the ID is not confirmed.
    assert ctx.client.get(f"/api/v1/encounters/{enc}", headers=auth(ctx, "researcher")).status_code == 404


def test_health_worker_cannot_play_audio_of_other_worker(ctx):
    enc = create_encounter(ctx, "hw_a")
    rec_id = upload(ctx, enc, n=1)[0].json()["id"]
    assert ctx.client.get(f"/api/v1/recordings/{rec_id}/audio", headers=auth(ctx, "hw_a2")).status_code == 404
    assert ctx.client.get(f"/api/v1/recordings/{rec_id}/audio", headers=auth(ctx, "admin_a")).status_code == 403


def test_only_clinician_can_review(ctx):
    enc = create_encounter(ctx, "hw_a")
    r = ctx.client.post(f"/api/v1/encounters/{enc}/reviews", headers=auth(ctx, "hw_a"),
                        json={"decision": "CONFIRM"})
    assert r.status_code == 403
