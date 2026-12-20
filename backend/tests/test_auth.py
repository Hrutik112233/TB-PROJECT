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
                           json={"email": "hw.a2@test.org", "password": PASSWORD}).status_code == 401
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
