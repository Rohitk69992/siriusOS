from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import logging

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import Engine, select

from app.auth.audit import cleanup_security_data
from app.auth.password import Argon2PasswordService
from app.auth.rate_limits import clear_rate_limit_buckets
from app.auth.service import initialize_owner
from app.core.config import AppSecuritySettings, DatabaseSettings
from app.database.session import create_session_factory, transaction_scope
from app.main import create_app
from app.models.owner import LoginAttempt, OwnerSession, SecurityEvent

TEST_PASSPHRASE = "aurora telescope obsidian cedar-horizon 2026!"


async def _get_preauth_csrf(client: httpx.AsyncClient, *, headers: dict[str, str] | None = None) -> str:
    r = await client.get("/api/v1/auth/csrf", headers=headers)
    assert r.status_code == 200
    return r.json()["csrf_token"]


@pytest.mark.anyio
async def test_persistent_rate_limiting_spoof_resistance_and_cooldown_recovery(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sec = AppSecuritySettings(
        environment="test",
        rate_limit_ip_max_failures=3,
        rate_limit_global_max_failures=6,
        rate_limit_base_cooldown_seconds=1,
        rate_limit_max_cooldown_seconds=5,
        rate_limit_window_seconds=300,
    )
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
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

    transport = httpx.ASGITransport(app=app, client=("198.51.100.10", 12345))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        # 3 wrong attempts trigger progressive cooldown even if client spoofs X-Forwarded-For
        for idx in range(3):
            csrf = await _get_preauth_csrf(client)
            r = await client.post(
                "/api/v1/auth/unlock",
                json={"password": f"wrong-passphrase-attempt-{idx}"},
                headers={
                    "X-CSRF-Token": csrf,
                    "X-Forwarded-For": f"203.0.113.{10 + idx}",  # Must be ignored from untrusted peer!
                },
            )
            assert r.status_code == 401

        # Count Argon2 verify calls on 4th throttled attempt to confirm pre-Argon2 rejection
        verify_calls = 0
        orig_verify = app.state.password_service.verify_password_bounded

        async def _spy_verify(stored_hash: str, candidate: str) -> bool:
            nonlocal verify_calls
            verify_calls += 1
            return await orig_verify(stored_hash, candidate)

        monkeypatch.setattr(app.state.password_service, "verify_password_bounded", _spy_verify)

        csrf4 = await _get_preauth_csrf(client)
        r4 = await client.post(
            "/api/v1/auth/unlock",
            json={"password": TEST_PASSPHRASE},
            headers={"X-CSRF-Token": csrf4, "X-Forwarded-For": "203.0.113.99"},
        )
        assert r4.status_code == 429
        assert int(r4.headers["retry-after"]) >= 1
        assert verify_calls == 0

    # Rate limit must persist across backend restart (PostgreSQL backed)
    restarted_app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=restarted_app, client=("198.51.100.10", 12346)),
        base_url="http://127.0.0.1",
    ) as client_restarted:
        csrf_persisted = await _get_preauth_csrf(client_restarted)
        r_persisted = await client_restarted.post(
            "/api/v1/auth/unlock",
            json={"password": TEST_PASSPHRASE},
            headers={"X-CSRF-Token": csrf_persisted},
        )
        assert r_persisted.status_code == 429

        # Recovers cleanly after bounded cooldown expires
        await asyncio.sleep(1.2)
        csrf_rec = await _get_preauth_csrf(client_restarted)
        r_ok = await client_restarted.post(
            "/api/v1/auth/unlock",
            json={"password": TEST_PASSPHRASE},
            headers={"X-CSRF-Token": csrf_rec},
        )
        assert r_ok.status_code == 200

    # Distributed IP attempts encounter owner-wide global ceiling & recover cleanly via CLI clear
    for ip_last in range(1, 7):
        t_dist = httpx.ASGITransport(app=app, client=(f"198.51.100.{100 + ip_last}", 12345))
        async with httpx.AsyncClient(transport=t_dist, base_url="http://127.0.0.1") as d_client:
            csrf_d = await _get_preauth_csrf(d_client)
            r_d = await d_client.post(
                "/api/v1/auth/unlock",
                json={"password": "distributed-wrong-guess-2026"},
                headers={"X-CSRF-Token": csrf_d},
            )
            assert r_d.status_code == 401

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("198.51.100.250", 12345)),
        base_url="http://127.0.0.1",
    ) as fresh_ip_client:
        csrf_g = await _get_preauth_csrf(fresh_ip_client)
        r_g = await fresh_ip_client.post(
            "/api/v1/auth/unlock",
            json={"password": TEST_PASSPHRASE},
            headers={"X-CSRF-Token": csrf_g},
        )
        assert r_g.status_code == 429

    with transaction_scope(sf) as db:
        assert clear_rate_limit_buckets(db) >= 1


@pytest.mark.anyio
async def test_trusted_proxy_xff_resolution(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    sec = AppSecuritySettings(
        environment="test",
        trusted_proxy_cidrs=["10.0.0.0/8"],
        rate_limit_ip_max_failures=2,
        rate_limit_base_cooldown_seconds=5,
    )
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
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

    transport = httpx.ASGITransport(app=app, client=("10.0.0.5", 44321))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        for _ in range(2):
            c = await _get_preauth_csrf(client)
            await client.post(
                "/api/v1/auth/unlock",
                json={"password": "wrong-passphrase-proxy-1"},
                headers={"X-CSRF-Token": c, "X-Forwarded-For": "203.0.113.55, 10.0.0.5"},
            )
        # Same proxy peer forwarding a different external client IP should still succeed
        c2 = await _get_preauth_csrf(client)
        r_other = await client.post(
            "/api/v1/auth/unlock",
            json={"password": TEST_PASSPHRASE},
            headers={"X-CSRF-Token": c2, "X-Forwarded-For": "203.0.113.77"},
        )
        assert r_other.status_code == 200


@pytest.mark.anyio
async def test_csrf_cors_and_origin_enforcement(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    sec = AppSecuritySettings(
        environment="test",
        allowed_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    )
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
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
        httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as c_a,
        httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as c_b,
    ):
        # Cross-origin & simple-form unlock blocked before authentication
        pre_csrf = await _get_preauth_csrf(c_a)
        assert (
            await c_a.post(
                "/api/v1/auth/unlock",
                data={"password": TEST_PASSPHRASE},
                headers={"X-CSRF-Token": pre_csrf},
            )
        ).status_code == 403
        assert (
            await c_a.post(
                "/api/v1/auth/unlock",
                json={"password": TEST_PASSPHRASE},
                headers={"X-CSRF-Token": pre_csrf, "Origin": "https://evil.example"},
            )
        ).status_code == 403
        assert (
            await c_a.post(
                "/api/v1/auth/unlock",
                json={"password": TEST_PASSPHRASE},
            )
        ).status_code == 403

        # Disallowed CORS preflight receives no Access-Control-Allow-Origin
        opt_bad = await c_a.options(
            "/api/v1/auth/unlock",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
        )
        assert "access-control-allow-origin" not in {k.lower() for k in opt_bad.headers.keys()}

        # Allowed CORS preflight returns exact trusted origin
        opt_ok = await c_a.options(
            "/api/v1/auth/unlock",
            headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"},
        )
        assert opt_ok.headers.get("access-control-allow-origin") == "http://localhost:5173"

        # Two authenticated sessions cannot cross-use CSRF tokens or reuse preauth tokens
        r_a = await c_a.post(
            "/api/v1/auth/unlock",
            json={"password": TEST_PASSPHRASE},
            headers={"X-CSRF-Token": pre_csrf, "Origin": "http://localhost:5173"},
        )
        assert r_a.status_code == 200
        csrf_a = r_a.json()["csrf_token"]

        pre_b = await _get_preauth_csrf(c_b)
        r_b = await c_b.post(
            "/api/v1/auth/unlock",
            json={"password": TEST_PASSPHRASE},
            headers={"X-CSRF-Token": pre_b},
        )
        csrf_b = r_b.json()["csrf_token"]
        assert csrf_a != csrf_b

        # Preauth token, missing token, wrong token, cross-session token, and cross-site all fail 403
        for bad_headers in (
            {},
            {"X-CSRF-Token": pre_csrf},
            {"X-CSRF-Token": csrf_b},
            {"X-CSRF-Token": "f" * 64},
            {"X-CSRF-Token": csrf_a, "Origin": "https://evil.example"},
            {"X-CSRF-Token": csrf_a, "Sec-Fetch-Site": "cross-site"},
        ):
            r_deny = await c_a.post("/api/v1/auth/logout", headers=bad_headers)
            assert r_deny.status_code == 403

        # Revoked session CSRF token cannot authorize actions
        assert (await c_a.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_a})).status_code == 200
        assert (await c_a.post("/api/v1/auth/logout-all", headers={"X-CSRF-Token": csrf_a})).status_code == 401


@pytest.mark.anyio
async def test_security_logging_sanitization_cleanup_and_prod_config_validation(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # 1. Production setting validation rejects insecure config cleanly
    for bad_prod_kwargs in (
        {"environment": "production"},  # missing CSRF secret
        {"environment": "production", "csrf_secret_key": "short"},
        {"environment": "production", "csrf_secret_key": "placeholder-secret-0123456789abcdef012345"},
        {
            "environment": "production",
            "csrf_secret_key": "X" * 40,
            "session_cookie_secure": False,
            "allowed_origins": ["https://vault.example"],
            "trusted_hosts": ["vault.example"],
        },
        {
            "environment": "production",
            "csrf_secret_key": "X" * 40,
            "allowed_origins": ["http://vault.example"],
            "trusted_hosts": ["vault.example"],
        },
        {
            "environment": "production",
            "csrf_secret_key": "X" * 40,
            "allowed_origins": ["*"],
            "trusted_hosts": ["vault.example"],
        },
        {
            "environment": "production",
            "csrf_secret_key": "X" * 40,
            "allowed_origins": ["https://vault.example"],
            "trusted_hosts": ["testserver"],
        },
    ):
        with pytest.raises(ValidationError):
            AppSecuritySettings(**bad_prod_kwargs)

    # 2. Log injection sanitization & zero leaked secrets in structured logs + DB events
    sec = AppSecuritySettings(environment="test")
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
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

    with caplog.at_level(logging.INFO, logger="siriusos.security"):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            c = await _get_preauth_csrf(client)
            r = await client.post(
                "/api/v1/auth/unlock",
                json={"password": TEST_PASSPHRASE},
                headers={
                    "X-CSRF-Token": c,
                    "User-Agent": "Mozilla/5.0\r\nFakeLog: forged",
                },
            )
            assert r.status_code == 200
            ev_resp = await client.get("/api/v1/auth/security-events?limit=10")
            assert ev_resp.status_code == 200
            assert len(ev_resp.json()["events"]) >= 2

    assert "\r" not in caplog.text
    assert TEST_PASSPHRASE not in caplog.text
    assert "$argon2id$" not in caplog.text

    # 3. Security retention cleanup removes expired/old rows while preserving active sessions
    now = datetime.now(timezone.utc)
    with transaction_scope(sf) as db:
        db.add(LoginAttempt(attempted_at=now - timedelta(days=45), ip_address="192.0.2.1", succeeded=False))
        db.flush()
        cleanup_counts = cleanup_security_data(db, settings=sec, now=now)
        assert cleanup_counts["deleted_login_attempts"] >= 1
        active_left = db.query(OwnerSession).filter(OwnerSession.revoked_at.is_(None)).count()
        assert active_left == 1
        events_left = db.query(SecurityEvent).count()
        assert events_left >= 2
