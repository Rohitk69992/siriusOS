from __future__ import annotations

import asyncio
import time
import uuid

import httpx
import pytest
from sqlalchemy import Engine, select

from app.auth.password import Argon2PasswordService
from app.auth.service import initialize_owner, reset_owner_password_admin
from app.core.config import AppSecuritySettings, DatabaseSettings
from app.core.security import hash_session_token
from app.database.session import create_session_factory
from app.main import create_app
from app.models.owner import Owner, OwnerSession

TEST_PASSPHRASE = "aurora telescope obsidian cedar-horizon 2026!"
NEW_PASSPHRASE = "vermilion orbit quartz solstice-cascade 2026!"


def _build_test_app(
    app_engine: Engine,
    test_settings: DatabaseSettings,
    **sec_overrides,
):
    sec = AppSecuritySettings(environment="test", **sec_overrides)
    return create_app(db_settings=test_settings, security_settings=sec, engine=app_engine), sec


async def _unlock_client(
    client: httpx.AsyncClient,
    password: str = TEST_PASSPHRASE,
    *,
    headers: dict[str, str] | None = None,
) -> tuple[httpx.Response, str]:
    csrf_resp = await client.get("/api/v1/auth/csrf")
    assert csrf_resp.status_code == 200
    preauth_csrf = csrf_resp.json()["csrf_token"]
    req_headers = {"X-CSRF-Token": preauth_csrf}
    if headers:
        req_headers.update(headers)
    resp = await client.post("/api/v1/auth/unlock", json={"password": password}, headers=req_headers)
    csrf_after = resp.json().get("csrf_token", "") if resp.status_code == 200 else ""
    return resp, csrf_after


@pytest.mark.anyio
async def test_route_inventory_and_fail_closed_uninitialized(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    app, sec = _build_test_app(app_engine, test_settings)

    paths = sorted(app.openapi()["paths"].keys())
    required_auth_and_health = {
        "/health",
        "/api/v1/health",
        "/api/v1/auth/status",
        "/api/v1/auth/setup",
        "/api/v1/auth/csrf",
        "/api/v1/auth/unlock",
        "/api/v1/auth/me",
        "/api/v1/auth/verify",
        "/api/v1/auth/sessions",
        "/api/v1/auth/sessions/{session_id}",
        "/api/v1/auth/logout",
        "/api/v1/auth/logout-all",
        "/api/v1/auth/password",
        "/api/v1/auth/security-events",
    }
    assert required_auth_and_health.issubset(set(paths))
    assert "/api/v1/workspace/reset" not in paths

    public_allowlist = {
        "/health",
        "/api/v1/health",
        "/api/v1/auth/status",
        "/api/v1/auth/setup",
        "/api/v1/auth/csrf",
        "/api/v1/auth/unlock",
    }

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        # Uninitialized workspace exposes setup availability locally while failing closed on unlock/protected routes
        status_resp = await client.get("/api/v1/auth/status")
        assert status_resp.status_code == 200
        assert status_resp.json()["initialized"] is False
        assert status_resp.json()["setup_available"] is True
        assert status_resp.json()["authenticated"] is False

        unlock_resp, _ = await _unlock_client(client, TEST_PASSPHRASE)
        assert unlock_resp.status_code == 401
        assert sec.resolved_session_cookie_name not in unlock_resp.cookies

        for route_path, path_spec in app.openapi()["paths"].items():
            if route_path in public_allowlist:
                continue
            sample_path = (
                route_path.replace("{session_id}", str(uuid.uuid4()))
                .replace("{collection_id}", str(uuid.uuid4()))
                .replace("{tag_id}", str(uuid.uuid4()))
                .replace("{resource_id}", str(uuid.uuid4()))
                .replace("{inbox_id}", str(uuid.uuid4()))
                .replace("{note_id}", str(uuid.uuid4()))
                .replace("{revision_id}", str(uuid.uuid4()))
                .replace("{attachment_id}", str(uuid.uuid4()))
                .replace("{task_id}", str(uuid.uuid4()))
                .replace("{project_id}", str(uuid.uuid4()))
                .replace("{milestone_id}", str(uuid.uuid4()))
                .replace("{log_id}", str(uuid.uuid4()))
                .replace("{experiment_id}", str(uuid.uuid4()))
                .replace("{goal_id}", str(uuid.uuid4()))
                .replace("{event_id}", str(uuid.uuid4()))
                .replace("{track_id}", str(uuid.uuid4()))
                .replace("{module_id}", str(uuid.uuid4()))
                .replace("{topic_id}", str(uuid.uuid4()))
                .replace("{activity_id}", str(uuid.uuid4()))
                .replace("{question_id}", str(uuid.uuid4()))
                .replace("{database_id}", str(uuid.uuid4()))
                .replace("{record_id}", str(uuid.uuid4()))
                .replace("{property_key}", "prop-key")
                .replace("{view_key}", "v-default")
                .replace("{view_id}", str(uuid.uuid4()))
                .replace("{target_type}", "note")
                .replace("{target_id}", str(uuid.uuid4()))
                .replace("{entity_type}", "note")
                .replace("{entity_id}", str(uuid.uuid4()))
                .replace("{period_type}", "weekly")
                .replace("{period_key}", "2026-12-W")
            )
            for method_name in path_spec:
                if method_name in {"get", "post", "put", "patch", "delete"}:
                    r = await client.request(method_name.upper(), sample_path)
                    assert r.status_code == 401, f"{method_name.upper()} {route_path} did not fail closed with 401 (got {r.status_code})"


@pytest.mark.anyio
async def test_unlock_cookies_headers_validation_and_session_lifecycle(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    app, sec = _build_test_app(app_engine, test_settings, max_active_sessions=3)
    sf = create_session_factory(app_engine)
    initialize_owner(
        sf,
        username="owner",
        display_name="Sirius Owner",
        password=TEST_PASSPHRASE,
        confirm_password=TEST_PASSPHRASE,
        password_service=Argon2PasswordService(sec),
        settings=sec,
    )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        # Invalid method & oversized body & missing password sanitization checks
        assert (await client.get("/api/v1/auth/unlock")).status_code == 405
        assert (await client.put("/api/v1/auth/me")).status_code == 405

        csrf_r = await client.get("/api/v1/auth/csrf")
        pre_csrf = csrf_r.json()["csrf_token"]
        bad_val = await client.post("/api/v1/auth/unlock", json={"password": ""}, headers={"X-CSRF-Token": pre_csrf})
        assert bad_val.status_code == 422
        assert "input" not in bad_val.text

        huge = await client.post(
            "/api/v1/auth/unlock",
            content=b'{"password":"' + (b"A" * 9000) + b'"}',
            headers={"Content-Type": "application/json", "X-CSRF-Token": pre_csrf},
        )
        assert huge.status_code == 413

        # Wrong password rejected safely
        wrong_r, _ = await _unlock_client(client, "incorrect-passphrase-12345")
        assert wrong_r.status_code == 401
        assert sec.resolved_session_cookie_name not in wrong_r.cookies

        # Successful unlock sets HttpOnly/SameSite cookie and stores SHA-256 digest only
        ok_r, csrf_tok = await _unlock_client(client, TEST_PASSPHRASE)
        assert ok_r.status_code == 200
        assert ok_r.headers["cache-control"] == "no-store"
        assert ok_r.headers["x-content-type-options"] == "nosniff"
        assert ok_r.headers["x-frame-options"] == "DENY"
        assert ok_r.headers["referrer-policy"] == "no-referrer"
        assert "default-src 'none'" in ok_r.headers["content-security-policy"]

        set_cookie_hdr = "; ".join(ok_r.headers.get_list("set-cookie"))
        assert "HttpOnly" in set_cookie_hdr
        assert "SameSite=strict" in set_cookie_hdr
        assert "Path=/" in set_cookie_hdr

        raw_cookie = client.cookies.get(sec.resolved_session_cookie_name)
        assert raw_cookie is not None and len(raw_cookie) >= 43

        with app_engine.connect() as conn:
            sess_row = conn.execute(select(OwnerSession.id, OwnerSession.token_hash)).one()
            assert sess_row.token_hash != raw_cookie
            assert sess_row.token_hash == hash_session_token(raw_cookie)
            assert sess_row.token_hash not in ok_r.text

        # Protected endpoints accept valid cookie
        verify_r = await client.get("/api/v1/auth/verify")
        assert verify_r.status_code == 200
        assert verify_r.json()["authorized"] is True
        me_r = await client.get("/api/v1/auth/me")
        assert me_r.status_code == 200
        assert me_r.json()["owner"]["username"] == "owner"

        # Forged cookie rejected
        forged_client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1",
            cookies={sec.resolved_session_cookie_name: "A" * 43},
        )
        async with forged_client:
            assert (await forged_client.get("/api/v1/auth/verify")).status_code == 401

    # Session persists across backend instance restart (fresh create_app)
    restarted_app, _ = _build_test_app(app_engine, test_settings, max_active_sessions=3)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=restarted_app),
        base_url="http://127.0.0.1",
        cookies={sec.resolved_session_cookie_name: raw_cookie},
    ) as client_restarted:
        assert (await client_restarted.get("/api/v1/auth/verify")).status_code == 200


@pytest.mark.anyio
async def test_session_expiration_limits_revocation_and_password_change(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    # 1. Idle & absolute lifetime + max_active_sessions=2 checks
    app, sec = _build_test_app(
        app_engine,
        test_settings,
        session_idle_timeout_seconds=1,
        session_absolute_lifetime_seconds=3,
        session_touch_interval_seconds=0,
        max_active_sessions=2,
    )
    sf = create_session_factory(app_engine)
    initialize_owner(
        sf,
        username="owner",
        display_name="Owner",
        password=TEST_PASSPHRASE,
        confirm_password=TEST_PASSPHRASE,
        password_service=Argon2PasswordService(sec),
        settings=sec,
    )

    transport = httpx.ASGITransport(app=app)
    async with (
        httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as c1,
        httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as c2,
        httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as c3,
    ):
        _, csrf1 = await _unlock_client(c1, TEST_PASSPHRASE)
        _, csrf2 = await _unlock_client(c2, TEST_PASSPHRASE)
        # 3rd login evicts oldest session #1 cleanly when max_active_sessions=2
        _, csrf3 = await _unlock_client(c3, TEST_PASSPHRASE)
        assert (await c1.get("/api/v1/auth/verify")).status_code == 401
        assert (await c2.get("/api/v1/auth/verify")).status_code == 200
        assert (await c3.get("/api/v1/auth/verify")).status_code == 200

        # Active list shows 2 sessions and marks c3 as current
        list_r = await c3.get("/api/v1/auth/sessions")
        assert list_r.status_code == 200
        sessions_data = list_r.json()["sessions"]
        assert len(sessions_data) == 2
        other_id = next(s["id"] for s in sessions_data if not s["is_current"])

        # Individual revocation revokes c2 while preserving c3
        del_r = await c3.delete(f"/api/v1/auth/sessions/{other_id}", headers={"X-CSRF-Token": csrf3})
        assert del_r.status_code == 200
        assert (await c2.get("/api/v1/auth/verify")).status_code == 401
        assert (await c3.delete(f"/api/v1/auth/sessions/{other_id}", headers={"X-CSRF-Token": csrf3})).status_code == 404
        assert (await c3.delete(f"/api/v1/auth/sessions/{uuid.uuid4()}", headers={"X-CSRF-Token": csrf3})).status_code == 404

        # Idle expiration enforced after 1.2s of inactivity
        await asyncio.sleep(1.2)
        assert (await c3.get("/api/v1/auth/verify")).status_code == 401

        # Absolute lifetime cannot be extended infinitely
        _, _csrf4 = await _unlock_client(c1, TEST_PASSPHRASE)
        for _ in range(5):
            await asyncio.sleep(0.65)
            r = await c1.get("/api/v1/auth/verify")
            if r.status_code == 401:
                break
        assert (await c1.get("/api/v1/auth/verify")).status_code == 401

    # 2. Password change revokes all sessions; admin reset also revokes all sessions
    app2, sec2 = _build_test_app(app_engine, test_settings)
    t2 = httpx.ASGITransport(app=app2)
    async with (
        httpx.AsyncClient(transport=t2, base_url="http://127.0.0.1") as dev_a,
        httpx.AsyncClient(transport=t2, base_url="http://127.0.0.1") as dev_b,
    ):
        r_a, csrf_a = await _unlock_client(dev_a, TEST_PASSPHRASE)
        saved_cookie_a = r_a.cookies.get(sec2.resolved_session_cookie_name)
        _, _csrf_b = await _unlock_client(dev_b, TEST_PASSPHRASE)

        pw_chg = await dev_a.post(
            "/api/v1/auth/password",
            json={
                "current_password": TEST_PASSPHRASE,
                "new_password": NEW_PASSPHRASE,
                "confirm_password": NEW_PASSPHRASE,
            },
            headers={"X-CSRF-Token": csrf_a},
        )
        assert pw_chg.status_code == 200
        assert pw_chg.json()["revoked_sessions"] >= 2
        assert pw_chg.json()["reauthentication_required"] is True

        # Replay of old cookie & dev_b cookie both fail
        assert (await dev_a.get("/api/v1/auth/verify")).status_code == 401
        assert (await dev_b.get("/api/v1/auth/verify")).status_code == 401
        async with httpx.AsyncClient(
            transport=t2,
            base_url="http://127.0.0.1",
            cookies={sec2.resolved_session_cookie_name: saved_cookie_a},
        ) as replay_client:
            assert (await replay_client.get("/api/v1/auth/verify")).status_code == 401

        # Old password fails unlock; new password succeeds
        assert (await _unlock_client(dev_a, TEST_PASSPHRASE))[0].status_code == 401
        ok_new, csrf_new = await _unlock_client(dev_a, NEW_PASSPHRASE)
        assert ok_new.status_code == 200

        # Logout revokes & replay fails; logout-all cleans everything
        assert (await dev_a.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_new})).status_code == 200
        assert (await dev_a.get("/api/v1/auth/verify")).status_code == 401

        _, csrf_all = await _unlock_client(dev_b, NEW_PASSPHRASE)
        reset_owner_password_admin(
            sf,
            new_password=TEST_PASSPHRASE,
            confirm_password=TEST_PASSPHRASE,
            password_service=Argon2PasswordService(sec2),
            settings=sec2,
        )
        assert (await dev_b.get("/api/v1/auth/verify")).status_code == 401
