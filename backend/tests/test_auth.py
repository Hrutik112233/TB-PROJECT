from app.models import User
from conftest import PASSWORD, auth


def test_login_returns_access_token_and_sets_refresh_cookie(ctx):
    r = ctx.client.post("/api/v1/auth/login", json={"email": "hw.a@test.org", "password": PASSWORD})
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer" and body["access_token"]
    assert "tb_refresh" in r.cookies
    assert "password_hash" not in body["user"]


def test_wrong_password_is_rejected(ctx):
    r = ctx.client.post("/api/v1/auth/login", json={"email": "hw.a@test.org", "password": "wrong-password-xx"})
    assert r.status_code == 401


def test_account_locks_after_repeated_failures(ctx):
    for _ in range(ctx.settings.lockout_attempts):
        ctx.client.post("/api/v1/auth/login", json={"email": "clin.a@test.org", "password": "nope-nope-nope"})
    r = ctx.client.post("/api/v1/auth/login", json={"email": "clin.a@test.org", "password": PASSWORD})
    assert r.status_code == 423


def test_inactive_user_cannot_log_in_or_use_existing_token(ctx):
    ctx.login("hw_a2")  # obtain a token while the account is still active
    with ctx.session_factory() as db:
        db.get(User, ctx.ids["hw_a2"]).active = False
        db.commit()
    assert ctx.client.post("/api/v1/auth/login",
                           json={"email": "hw.a2@test.org", "password": PASSWORD}).status_code == 403
    assert ctx.client.get("/api/v1/auth/me", headers=auth(ctx, "hw_a2")).status_code == 401


def test_refresh_rotates_and_old_token_cannot_be_reused(ctx):
    ctx.login("hw_a")
    first_cookie = ctx.client.cookies.get("tb_refresh")
    r = ctx.client.post("/api/v1/auth/refresh")
    assert r.status_code == 200
    assert ctx.client.cookies.get("tb_refresh") != first_cookie

    ctx.client.cookies.set("tb_refresh", first_cookie)
    assert ctx.client.post("/api/v1/auth/refresh").status_code == 401


def test_logout_revokes_refresh_token(ctx):
    ctx.login("hw_a")
    ctx.client.post("/api/v1/auth/logout")
    assert ctx.client.post("/api/v1/auth/refresh").status_code == 401


def test_requests_without_token_are_unauthorized(ctx):
    assert ctx.client.get("/api/v1/encounters").status_code == 401


def test_trial_login_gives_isolated_health_worker_session(ctx):
    r = ctx.client.post("/api/v1/auth/trial")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user"]["role"] == "health_worker"
    assert body["user"]["email"].startswith("trial-")
    me = ctx.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200


def test_each_trial_click_gets_a_new_account(ctx):
    first = ctx.client.post("/api/v1/auth/trial").json()["user"]["id"]
    second = ctx.client.post("/api/v1/auth/trial").json()["user"]["id"]
    assert first != second


def test_trial_is_unavailable_when_disabled(ctx, settings):
    from fastapi.testclient import TestClient
    from app.main import create_app

    off = create_app(settings.model_copy(update={"trial_enabled": False}), ml=ctx.ml, create_tables=False)
    assert TestClient(off).post("/api/v1/auth/trial").status_code == 404


def test_account_request_waits_for_admin_approval(ctx):
    body = {"email": "new.nurse@test.org", "password": "a-long-new-password", "full_name": "New Nurse",
            "site_code": "SITE-A"}
    r = ctx.client.post("/api/v1/auth/register", json=body)
    assert r.status_code == 202, r.text

    pending = ctx.client.post("/api/v1/auth/login", json={"email": body["email"], "password": body["password"]})
    assert pending.status_code == 403
    assert "approve" in pending.text

    ctx.client.post("/api/v1/auth/login", json={"email": body["email"], "password": "wrong-password-xx"})
    listing = ctx.client.get("/api/v1/users", headers=auth(ctx, "admin_a")).json()
    new_id = next(u["id"] for u in listing if u["email"] == body["email"])
    assert ctx.client.patch(f"/api/v1/users/{new_id}", headers=auth(ctx, "admin_a"),
                            json={"active": True}).status_code == 200

    approved = ctx.client.post("/api/v1/auth/login", json={"email": body["email"], "password": body["password"]})
    assert approved.status_code == 200


def test_account_request_rejects_unknown_site_and_duplicate_email(ctx):
    base = {"email": "dup@test.org", "password": "a-long-new-password", "full_name": "Dup", "site_code": "NOPE"}
    assert ctx.client.post("/api/v1/auth/register", json=base).status_code == 422
    base["site_code"] = "SITE-A"
    assert ctx.client.post("/api/v1/auth/register", json=base).status_code == 202
    assert ctx.client.post("/api/v1/auth/register", json=base).status_code == 409


def test_request_is_stored_without_site_privileges(ctx):
    body = {"email": "priv@test.org", "password": "a-long-new-password", "full_name": "Priv", "site_code": "SITE-A"}
    ctx.client.post("/api/v1/auth/register", json=body)
    with ctx.session_factory() as db:
        from sqlalchemy import select
        from app.models import User
        user = db.scalar(select(User).where(User.email == "priv@test.org"))
        assert user.active is False and user.role == "health_worker"
