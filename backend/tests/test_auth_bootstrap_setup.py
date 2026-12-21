from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import Engine, func, select, update

from app.auth.audit import cleanup_security_data
from app.auth.service import initialize_owner, issue_bootstrap_setup_token
from app.auth.password import Argon2PasswordService
from app.cli import owner_admin
from app.core.config import AppSecuritySettings, DatabaseSettings
from app.core.exceptions import SetupForbiddenError
from app.core.security import hash_session_token
from app.database.session import create_session_factory, transaction_scope
from app.main import create_app
from app.models.owner import Owner, OwnerBootstrapToken, SecurityEvent

CHOSEN_PASSPHRASE = "aurora nebula cosmos zenith 2026! ✨"
NEXT_PASSPHRASE = "vermilion orbit quartz solstice-cascade 2026!"


def _build_test_app(
    app_engine: Engine,
    test_settings: DatabaseSettings,
    **sec_overrides,
):
    sec = AppSecuritySettings(environment="test", **sec_overrides)
    return create_app(db_settings=test_settings, security_settings=sec, engine=app_engine), sec


async def _fetch_preauth_csrf(client: httpx.AsyncClient) -> str:
    resp = await client.get("/api/v1/auth/csrf")
    assert resp.status_code == 200
    return resp.json()["csrf_token"]


async def _post_setup(
    client: httpx.AsyncClient,
    *,
    bootstrap_token: str,
    password: str,
    confirm_password: str,
    display_name: str = "",
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    csrf = await _fetch_preauth_csrf(client)
    req_headers = {"X-CSRF-Token": csrf}
    if headers:
        req_headers.update(headers)
    return await client.post(
        "/api/v1/auth/setup",
        json={
            "bootstrap_token": bootstrap_token,
            "display_name": display_name,
            "password": password,
            "confirm_password": confirm_password,
        },
        headers=req_headers,
    )


@pytest.mark.anyio
async def test_cli_bootstrap_token_lifecycle_and_web_setup_flow(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("SIRIUSOS_USE_TEST_DB", "1")
    app, sec = _build_test_app(app_engine, test_settings)
    sf = create_session_factory(app_engine)

    # Generate first-time setup token via administrative CLI
    rc = owner_admin.main(["--target", "test", "generate-setup-token"])
    assert rc == 0
    cli_payload = json.loads(capsys.readouterr().out)
    assert cli_payload["status"] == "setup_token_issued"
    raw_token = cli_payload["bootstrap_token"]
    assert len(raw_token) >= 32

    # Generate a second token to verify completing setup revokes unused sibling tokens
    rc2 = owner_admin.main(["--target", "test", "generate-setup-token"])
    assert rc2 == 0
    raw_token_2 = json.loads(capsys.readouterr().out)["bootstrap_token"]

    # Database stores SHA-256 digest only (never plaintext bootstrap token)
    with app_engine.connect() as conn:
        hashes = conn.execute(select(OwnerBootstrapToken.token_hash)).scalars().all()
        assert len(hashes) == 2
        assert hash_session_token(raw_token) in hashes
        assert raw_token not in hashes
        events_dump = json.dumps(conn.execute(select(SecurityEvent.details)).scalars().all())
        assert raw_token not in events_dump

    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 51001))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:5173") as client:
        st_before = await client.get("/api/v1/auth/status")
        assert st_before.status_code == 200
        assert st_before.json() == {
            "initialized": False,
            "setup_available": True,
            "authenticated": False,
            "password_policy": {
                "min_length": sec.password_min_length,
                "max_length": sec.password_max_length,
            },
            "owner": None,
            "current_session_id": None,
            "session_expires_at": None,
            "session_last_seen_at": None,
            "idle_timeout_seconds": None,
        }

        # CSRF & Origin must be enforced on setup endpoint
        no_csrf = await client.post(
            "/api/v1/auth/setup",
            json={
                "bootstrap_token": raw_token,
                "display_name": "Explorer",
                "password": CHOSEN_PASSPHRASE,
                "confirm_password": CHOSEN_PASSPHRASE,
            },
        )
        assert no_csrf.status_code == 403

        bad_origin_csrf = await _fetch_preauth_csrf(client)
        bad_origin = await client.post(
            "/api/v1/auth/setup",
            json={
                "bootstrap_token": raw_token,
                "display_name": "Explorer",
                "password": CHOSEN_PASSPHRASE,
                "confirm_password": CHOSEN_PASSPHRASE,
            },
            headers={"X-CSRF-Token": bad_origin_csrf, "Origin": "https://evil.example"},
        )
        assert bad_origin.status_code == 403

        # Confirmation mismatch & weak password reject cleanly without consuming the valid token
        mismatch_r = await _post_setup(
            client,
            bootstrap_token=raw_token,
            password=CHOSEN_PASSPHRASE,
            confirm_password=CHOSEN_PASSPHRASE + "x",
            display_name="Explorer",
        )
        assert mismatch_r.status_code == 422
        assert CHOSEN_PASSPHRASE not in mismatch_r.text

        weak_r = await _post_setup(
            client,
            bootstrap_token=raw_token,
            password="too-short",
            confirm_password="too-short",
        )
        assert weak_r.status_code == 422

        # Valid owner setup initializes owner with owner-selected passphrase and optional empty display name
        ok_r = await _post_setup(
            client,
            bootstrap_token=raw_token,
            password=CHOSEN_PASSPHRASE,
            confirm_password=CHOSEN_PASSPHRASE,
            display_name="  Sirius \r\n Explorer  ",
        )
        assert ok_r.status_code == 200
        assert ok_r.headers["cache-control"] == "no-store"
        assert ok_r.json() == {
            "initialized": True,
            "setup_available": False,
            "redirect_to_login": True,
        }
        assert sec.resolved_session_cookie_name not in ok_r.cookies

        # Post-setup status permanently disables setup and rejects any further setup/token issuance
        st_after = await client.get("/api/v1/auth/status")
        assert st_after.status_code == 200
        assert st_after.json()["initialized"] is True
        assert st_after.json()["setup_available"] is False
        assert st_after.json()["authenticated"] is False

        replay_r = await _post_setup(
            client,
            bootstrap_token=raw_token,
            password=NEXT_PASSPHRASE,
            confirm_password=NEXT_PASSPHRASE,
        )
        assert replay_r.status_code == 409

        sibling_r = await _post_setup(
            client,
            bootstrap_token=raw_token_2,
            password=NEXT_PASSPHRASE,
            confirm_password=NEXT_PASSPHRASE,
        )
        assert sibling_r.status_code == 409

        # CLI token generation is permanently blocked once owner exists
        rc_post = owner_admin.main(["--target", "test", "generate-setup-token"])
        assert rc_post == 1

        # Verify database state: 1 owner, Argon2id hash, token 1 consumed, token 2 revoked
        with app_engine.connect() as conn:
            owner_row = conn.execute(
                select(Owner.username, Owner.display_name, Owner.password_hash, Owner.credential_version)
            ).one()
            assert owner_row.username == "owner"
            assert owner_row.display_name == "Sirius Explorer"
            assert owner_row.password_hash.startswith("$argon2id$v=19$m=65536,t=3,p=1$")
            assert CHOSEN_PASSPHRASE not in owner_row.password_hash

            t1 = conn.execute(
                select(OwnerBootstrapToken.consumed_at, OwnerBootstrapToken.revoked_at, OwnerBootstrapToken.consumed_by_ip)
                .where(OwnerBootstrapToken.token_hash == hash_session_token(raw_token))
            ).one()
            assert t1.consumed_at is not None
            assert t1.revoked_at is None
            assert t1.consumed_by_ip == "127.0.0.1"

            t2 = conn.execute(
                select(OwnerBootstrapToken.consumed_at, OwnerBootstrapToken.revoked_at)
                .where(OwnerBootstrapToken.token_hash == hash_session_token(raw_token_2))
            ).one()
            assert t2.consumed_at is None
            assert t2.revoked_at is not None

        # Owner can now sign in cleanly via normal login endpoint with chosen passphrase
        login_csrf = await _fetch_preauth_csrf(client)
        unlock_r = await client.post(
            "/api/v1/auth/unlock",
            json={"password": CHOSEN_PASSPHRASE},
            headers={"X-CSRF-Token": login_csrf},
        )
        assert unlock_r.status_code == 200
        assert unlock_r.json()["owner"]["display_name"] == "Sirius Explorer"

        st_authed = await client.get("/api/v1/auth/status")
        assert st_authed.status_code == 200
        assert st_authed.json()["authenticated"] is True
        assert st_authed.json()["setup_available"] is False
        assert st_authed.json()["owner"]["display_name"] == "Sirius Explorer"


@pytest.mark.anyio
async def test_bootstrap_token_expiry_invalid_token_and_rate_limit(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    app, sec = _build_test_app(
        app_engine,
        test_settings,
        rate_limit_setup_max_failures=3,
        rate_limit_base_cooldown_seconds=30,
    )
    sf = create_session_factory(app_engine)
    issued = issue_bootstrap_setup_token(sf, settings=sec)

    # Expire issued token while respecting DB check constraint expires_at > created_at
    with transaction_scope(sf) as db:
        now_dt = datetime.now(timezone.utc)
        db.execute(
            update(OwnerBootstrapToken)
            .where(OwnerBootstrapToken.id == issued.token_id)
            .values(
                created_at=now_dt - timedelta(minutes=20),
                expires_at=now_dt - timedelta(minutes=1),
            )
        )

    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 51002))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:5173") as client:
        expired_r = await _post_setup(
            client,
            bootstrap_token=issued.raw_token,
            password=CHOSEN_PASSPHRASE,
            confirm_password=CHOSEN_PASSPHRASE,
        )
        assert expired_r.status_code == 401
        assert expired_r.json()["code"] == "bootstrap_token_invalid"

        # Repeated invalid token attempts trigger uniform 401 followed by 429 rate limit
        r2 = await _post_setup(
            client,
            bootstrap_token="wrong-token-value-12345678901234567890",
            password=CHOSEN_PASSPHRASE,
            confirm_password=CHOSEN_PASSPHRASE,
        )
        assert r2.status_code == 401
        assert r2.json()["detail"] == expired_r.json()["detail"]

        r3 = await _post_setup(
            client,
            bootstrap_token="malformed",
            password=CHOSEN_PASSPHRASE,
            confirm_password=CHOSEN_PASSPHRASE,
        )
        assert r3.status_code == 401

        r4 = await _post_setup(
            client,
            bootstrap_token=issued.raw_token,
            password=CHOSEN_PASSPHRASE,
            confirm_password=CHOSEN_PASSPHRASE,
        )
        assert r4.status_code == 429
        assert int(r4.headers["retry-after"]) >= 1

    with app_engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(Owner)).scalar_one() == 0

    # Cleanup prunes stale consumed/revoked/expired bootstrap tokens
    with transaction_scope(sf) as db:
        db.execute(
            update(OwnerBootstrapToken)
            .where(OwnerBootstrapToken.id == issued.token_id)
            .values(
                created_at=datetime.now(timezone.utc) - timedelta(days=3),
                expires_at=datetime.now(timezone.utc) - timedelta(days=2),
            )
        )
        counts = cleanup_security_data(db, settings=sec)
        assert counts["deleted_bootstrap_tokens"] >= 1


@pytest.mark.anyio
async def test_concurrent_setup_requests_enforce_single_owner(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    app, sec = _build_test_app(app_engine, test_settings)
    sf = create_session_factory(app_engine)
    t1 = issue_bootstrap_setup_token(sf, settings=sec).raw_token
    t2 = issue_bootstrap_setup_token(sf, settings=sec).raw_token

    async def _run_setup(tok: str) -> int:
        transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 51003))
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:5173") as client:
            r = await _post_setup(
                client,
                bootstrap_token=tok,
                password=CHOSEN_PASSPHRASE,
                confirm_password=CHOSEN_PASSPHRASE,
            )
            return r.status_code

    statuses = await asyncio.gather(_run_setup(t1), _run_setup(t2))
    assert sorted(statuses) == [200, 409]

    with app_engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(Owner)).scalar_one() == 1
        active_tokens = conn.execute(
            select(func.count())
            .select_from(OwnerBootstrapToken)
            .where(OwnerBootstrapToken.consumed_at.is_(None), OwnerBootstrapToken.revoked_at.is_(None))
        ).scalar_one()
        assert active_tokens == 0


@pytest.mark.anyio
async def test_bootstrap_blocked_on_untrusted_ip_and_production_defaults(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    # Remote client via trusted proxy must not see or invoke bootstrap setup
    app, sec = _build_test_app(
        app_engine,
        test_settings,
        trusted_proxy_cidrs=["10.0.0.0/8"],
        bootstrap_allowed_cidrs=["127.0.0.1/32", "::1/128"],
    )
    sf = create_session_factory(app_engine)
    token = issue_bootstrap_setup_token(sf, settings=sec).raw_token

    remote_transport = httpx.ASGITransport(app=app, client=("10.0.0.5", 51004))
    async with httpx.AsyncClient(transport=remote_transport, base_url="http://127.0.0.1:5173") as client:
        remote_hdrs = {"X-Forwarded-For": "198.51.100.44"}
        st = await client.get("/api/v1/auth/status", headers=remote_hdrs)
        assert st.status_code == 200
        assert st.json()["initialized"] is False
        assert st.json()["setup_available"] is False

        denied = await _post_setup(
            client,
            bootstrap_token=token,
            password=CHOSEN_PASSPHRASE,
            confirm_password=CHOSEN_PASSPHRASE,
            headers=remote_hdrs,
        )
        assert denied.status_code == 403
        assert denied.json()["code"] == "setup_forbidden"

    # Production environment fails closed for bootstrap setup unless explicitly authorized
    prod_sec = AppSecuritySettings(
        environment="production",
        csrf_secret_key=SecretStr("0123456789abcdef0123456789abcdef"),
        trusted_hosts=["sirius.local"],
        allowed_origins=["https://sirius.local"],
        cors_allowed_origins=["https://sirius.local"],
    )
    assert prod_sec.resolved_bootstrap_setup_enabled is False
    assert prod_sec.is_bootstrap_client_allowed("127.0.0.1") is False

    with pytest.raises(SetupForbiddenError):
        issue_bootstrap_setup_token(sf, settings=prod_sec)

    with pytest.raises(ValueError, match="bootstrap_production_explicitly_enabled"):
        AppSecuritySettings(
            environment="production",
            csrf_secret_key=SecretStr("0123456789abcdef0123456789abcdef"),
            trusted_hosts=["sirius.local"],
            allowed_origins=["https://sirius.local"],
            cors_allowed_origins=["https://sirius.local"],
            bootstrap_setup_enabled=True,
        )
    with pytest.raises(ValueError, match="Unrestricted 0.0.0.0/0"):
        AppSecuritySettings(
            environment="production",
            csrf_secret_key=SecretStr("0123456789abcdef0123456789abcdef"),
            trusted_hosts=["sirius.local"],
            allowed_origins=["https://sirius.local"],
            cors_allowed_origins=["https://sirius.local"],
            bootstrap_setup_enabled=True,
            bootstrap_production_explicitly_enabled=True,
            bootstrap_allowed_cidrs=["0.0.0.0/0"],
        )
    with pytest.raises(ValueError, match="loopback/private ranges"):
        AppSecuritySettings(
            environment="production",
            csrf_secret_key=SecretStr("0123456789abcdef0123456789abcdef"),
            trusted_hosts=["sirius.local"],
            allowed_origins=["https://sirius.local"],
            cors_allowed_origins=["https://sirius.local"],
            bootstrap_setup_enabled=True,
            bootstrap_production_explicitly_enabled=True,
            bootstrap_allowed_cidrs=["93.184.216.0/24"],
        )


def test_initialize_owner_via_cli_or_service_revokes_active_bootstrap_tokens(
    clean_test_db: None,
    app_engine: Engine,
) -> None:
    sec = AppSecuritySettings(environment="test")
    sf = create_session_factory(app_engine)
    issue_bootstrap_setup_token(sf, settings=sec)

    initialize_owner(
        sf,
        username="owner",
        display_name="",
        password=CHOSEN_PASSPHRASE,
        confirm_password=CHOSEN_PASSPHRASE,
        password_service=Argon2PasswordService(sec),
        settings=sec,
    )

    with app_engine.connect() as conn:
        active = conn.execute(
            select(func.count())
            .select_from(OwnerBootstrapToken)
            .where(OwnerBootstrapToken.consumed_at.is_(None), OwnerBootstrapToken.revoked_at.is_(None))
        ).scalar_one()
        assert active == 0
