from __future__ import annotations

import asyncio
import json
import socket
import subprocess
import tempfile
import threading
import time

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
import httpx
import pytest
from sqlalchemy import Engine, func, select
import uvicorn
from websockets.sync.client import connect as ws_connect

from app.auth.password import Argon2PasswordService
from app.auth.service import change_owner_password, initialize_owner, unlock_workspace
from app.auth.sessions import create_session_for_owner, revoke_single_session, validate_session_token
from app.core.config import AppSecuritySettings, DatabaseSettings
from app.core.exceptions import AuthenticationFailedError
from app.database.session import create_session_factory, transaction_scope
from app.main import create_app
from app.models.owner import LoginAttempt, Owner, OwnerSession

TEST_PASSPHRASE = "aurora telescope obsidian cedar-horizon 2026!"
NEW_PASSPHRASE = "vermilion orbit quartz solstice-cascade 2026!"
EDGE_EXE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.mark.anyio
async def test_concurrent_rate_limit_cannot_bypass_threshold(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    sec = AppSecuritySettings(
        environment="test",
        rate_limit_ip_max_failures=3,
        rate_limit_global_max_failures=10,
        argon2_max_concurrent_verifications=4,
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

    transport = httpx.ASGITransport(app=app, client=("198.51.100.42", 22222))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        csrf_resp = await client.get("/api/v1/auth/csrf")
        pre_csrf = csrf_resp.json()["csrf_token"]

        async def _fire(idx: int) -> int:
            r = await client.post(
                "/api/v1/auth/unlock",
                json={"password": f"concurrent-bad-guess-{idx}"},
                headers={"X-CSRF-Token": pre_csrf},
            )
            return r.status_code

        codes = await asyncio.gather(*[_fire(i) for i in range(8)])

    assert codes.count(401) <= 3
    assert codes.count(429) >= 5
    with app_engine.connect() as conn:
        attempts = conn.execute(select(func.count()).select_from(LoginAttempt)).scalar_one()
        assert attempts <= 3


@pytest.mark.anyio
async def test_login_racing_password_change_fails_closed_no_stale_rehash(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    sec = AppSecuritySettings(environment="test")
    pw_service = Argon2PasswordService(sec)
    sf = create_session_factory(app_engine)
    owner = initialize_owner(
        sf,
        username="owner",
        display_name="Owner",
        password=TEST_PASSPHRASE,
        confirm_password=TEST_PASSPHRASE,
        password_service=pw_service,
        settings=sec,
    )

    # Seed an active session for password change
    with transaction_scope(sf) as db:
        db_owner = db.scalar(select(Owner).where(Owner.id == owner.id))
        assert db_owner is not None
        active_sess, _, _ = create_session_for_owner(
            db,
            owner=db_owner,
            client_ip="127.0.0.1",
            user_agent="pytest-race",
            request_id="race-init",
            settings=sec,
        )
        sess_id = active_sess.id

    verify_entered = asyncio.Event()
    proceed_after_change = asyncio.Event()
    orig_verify = pw_service.verify_password_bounded

    async def _paused_verify(stored_hash: str, candidate: str) -> bool:
        ok = await orig_verify(stored_hash, candidate)
        verify_entered.set()
        await proceed_after_change.wait()
        return ok

    pw_service.verify_password_bounded = _paused_verify  # type: ignore[method-assign]

    async def _slow_old_login() -> str:
        try:
            await unlock_workspace(
                sf,
                candidate_password=TEST_PASSPHRASE,
                client_ip="127.0.0.1",
                user_agent="slow-race",
                request_id="slow-login",
                password_service=pw_service,
                settings=sec,
            )
            return "issued"
        except AuthenticationFailedError:
            return "rejected_stale_credential"

    login_task = asyncio.create_task(_slow_old_login())
    await verify_entered.wait()

    # Run password change concurrently while old-password Argon2id is in flight
    fast_pw_service = Argon2PasswordService(sec)
    await change_owner_password(
        sf,
        owner_id=owner.id,
        session_id=sess_id,
        current_password=TEST_PASSPHRASE,
        new_password=NEW_PASSPHRASE,
        confirm_password=NEW_PASSPHRASE,
        client_ip="127.0.0.1",
        request_id="race-pw-change",
        password_service=fast_pw_service,
        settings=sec,
    )
    proceed_after_change.set()
    race_outcome = await login_task
    assert race_outcome == "rejected_stale_credential"

    with app_engine.connect() as conn:
        active_sessions = conn.execute(
            select(func.count()).select_from(OwnerSession).where(OwnerSession.revoked_at.is_(None))
        ).scalar_one()
        final_hash = conn.execute(select(Owner.password_hash)).scalar_one()
        assert active_sessions == 0
        assert fast_pw_service.verify_password(final_hash, NEW_PASSPHRASE) is True


def test_revoked_session_cannot_be_resurrected_by_last_seen_refresh(
    clean_test_db: None,
    app_engine: Engine,
) -> None:
    sec = AppSecuritySettings(environment="test", session_touch_interval_seconds=0)
    sf = create_session_factory(app_engine)
    owner = initialize_owner(
        sf,
        username="owner",
        display_name="Owner",
        password=TEST_PASSPHRASE,
        confirm_password=TEST_PASSPHRASE,
        password_service=Argon2PasswordService(sec),
        settings=sec,
    )
    with transaction_scope(sf) as db:
        o = db.scalar(select(Owner).where(Owner.id == owner.id))
        assert o is not None
        sess, raw_tok, _ = create_session_for_owner(
            db,
            owner=o,
            client_ip="127.0.0.1",
            user_agent="pytest",
            request_id="rev-race",
            settings=sec,
        )
        sess_id = sess.id

    with transaction_scope(sf) as db1:
        assert revoke_single_session(db1, owner_id=owner.id, session_id=sess_id) is True

    with transaction_scope(sf) as db2:
        assert validate_session_token(db2, raw_token=raw_tok, settings=sec) is None


def test_real_chromium_browser_httponly_cookie_storage_and_csrf_boundary(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    """
    Spin up a real ephemeral uvicorn HTTP server + real headless Microsoft Edge (Chromium)
    to verify browser-enforced HttpOnly cookies, zero Web Storage credential leakage,
    CSRF enforcement, cross-origin rejection, and logout invalidation.
    """
    api_port = _find_free_port()
    evil_port = _find_free_port()
    cdp_port = _find_free_port()

    sec = AppSecuritySettings(
        environment="test",
        allowed_origins=[f"http://127.0.0.1:{api_port}"],
        trusted_hosts=["127.0.0.1", "localhost"],
    )
    sf = create_session_factory(app_engine)
    initialize_owner(
        sf,
        username="owner",
        display_name="Browser Owner",
        password=TEST_PASSPHRASE,
        confirm_password=TEST_PASSPHRASE,
        password_service=Argon2PasswordService(sec),
        settings=sec,
    )

    api_app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)

    # Mount an isolated test-only HTML harness on the test server instance (never inside app/main.py)
    @api_app.get("/__test_harness__", response_class=HTMLResponse, include_in_schema=False)
    def _harness_page() -> str:
        return "<!doctype html><html><body>SiriusOS Auth Browser Verification</body></html>"

    evil_app = FastAPI()

    @evil_app.get("/", response_class=HTMLResponse)
    def _evil_page() -> str:
        return "<!doctype html><html><body>Untrusted Origin</body></html>"

    srv_api = uvicorn.Server(uvicorn.Config(api_app, host="127.0.0.1", port=api_port, log_level="warning"))
    srv_evil = uvicorn.Server(uvicorn.Config(evil_app, host="127.0.0.1", port=evil_port, log_level="warning"))

    t_api = threading.Thread(target=srv_api.run, daemon=True)
    t_evil = threading.Thread(target=srv_evil.run, daemon=True)
    t_api.start()
    t_evil.start()

    try:
        with httpx.Client(trust_env=False) as direct_http:
            for _ in range(40):
                try:
                    if direct_http.get(f"http://127.0.0.1:{api_port}/health", timeout=0.5).status_code == 200:
                        if direct_http.get(f"http://127.0.0.1:{evil_port}/", timeout=0.5).status_code == 200:
                            break
                except Exception:
                    time.sleep(0.15)

        with tempfile.TemporaryDirectory() as user_data_dir:
            edge_proc = subprocess.Popen(
                [
                    EDGE_EXE,
                    "--headless=new",
                    "--disable-gpu",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--no-proxy-server",
                    f"--user-data-dir={user_data_dir}",
                    f"--remote-debugging-port={cdp_port}",
                    "--remote-allow-origins=*",
                    f"http://127.0.0.1:{api_port}/__test_harness__",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                ws_url: str | None = None
                with httpx.Client(trust_env=False) as cdp_http:
                    for _ in range(50):
                        try:
                            targets = cdp_http.get(f"http://localhost:{cdp_port}/json/list", timeout=1.0).json()
                            page = next(
                                (t for t in targets if t.get("type") == "page" and f":{api_port}" in t.get("url", "")),
                                None,
                            )
                            if page and page.get("webSocketDebuggerUrl"):
                                ws_url = page["webSocketDebuggerUrl"].replace("127.0.0.1", "localhost")
                                break
                        except Exception:
                            time.sleep(0.2)

                assert ws_url is not None, "Failed attaching to Chromium CDP target"

                with ws_connect(ws_url, open_timeout=5, proxy=None) as ws:
                    msg_id = 0

                    def _cdp(method: str, params: dict | None = None) -> dict:
                        nonlocal msg_id
                        msg_id += 1
                        ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
                        while True:
                            raw = json.loads(ws.recv())
                            if raw.get("id") == msg_id:
                                return raw

                    js_flow = f"""
                    (async () => {{
                        const csrfPreRes = await fetch('/api/v1/auth/csrf', {{ credentials: 'include' }});
                        const csrfPre = await csrfPreRes.json();
                        const preCookieVisible = document.cookie;

                        const unlockRes = await fetch('/api/v1/auth/unlock', {{
                            method: 'POST',
                            credentials: 'include',
                            headers: {{
                                'Content-Type': 'application/json',
                                'X-CSRF-Token': csrfPre.csrf_token
                            }},
                            body: JSON.stringify({{ password: {json.dumps(TEST_PASSPHRASE)} }})
                        }});
                        const unlockBody = await unlockRes.json();
                        const postCookieVisible = document.cookie;

                        const verifyRes = await fetch('/api/v1/auth/verify', {{ credentials: 'include' }});
                        const verifyBody = await verifyRes.json();

                        const noCsrfLogoutRes = await fetch('/api/v1/auth/logout', {{
                            method: 'POST',
                            credentials: 'include'
                        }});

                        const logoutRes = await fetch('/api/v1/auth/logout', {{
                            method: 'POST',
                            credentials: 'include',
                            headers: {{ 'X-CSRF-Token': unlockBody.csrf_token }}
                        }});
                        const afterLogoutVerify = await fetch('/api/v1/auth/verify', {{ credentials: 'include' }});

                        return {{
                            unlockStatus: unlockRes.status,
                            verifyStatus: verifyRes.status,
                            verifyAuthorized: verifyBody.authorized,
                            noCsrfLogoutStatus: noCsrfLogoutRes.status,
                            logoutStatus: logoutRes.status,
                            afterLogoutVerifyStatus: afterLogoutVerify.status,
                            preCookieVisible,
                            postCookieVisible,
                            localStorageLen: window.localStorage.length,
                            sessionStorageLen: window.sessionStorage.length
                        }};
                    }})()
                    """
                    eval_res = _cdp(
                        "Runtime.evaluate",
                        {"expression": js_flow, "awaitPromise": True, "returnByValue": True},
                    )
                    browser_out = eval_res["result"]["result"]["value"]

                    assert browser_out["unlockStatus"] == 200
                    assert browser_out["verifyStatus"] == 200
                    assert browser_out["verifyAuthorized"] is True
                    assert browser_out["noCsrfLogoutStatus"] == 403
                    assert browser_out["logoutStatus"] == 200
                    assert browser_out["afterLogoutVerifyStatus"] == 401
                    assert "siriusos_session" not in browser_out["postCookieVisible"]
                    assert "siriusos_preauth_csrf" not in browser_out["preCookieVisible"]
                    assert browser_out["localStorageLen"] == 0
                    assert browser_out["sessionStorageLen"] == 0

                    # Cross-origin fetch from untrusted evil_port must be blocked by browser CORS
                    _cdp("Page.navigate", {"url": f"http://localhost:{evil_port}/"})
                    time.sleep(0.5)
                    cross_js = f"""
                    (async () => {{
                        try {{
                            const r = await fetch('http://127.0.0.1:{api_port}/api/v1/auth/csrf', {{ credentials: 'include' }});
                            return {{ blocked: false, status: r.status }};
                        }} catch (err) {{
                            return {{ blocked: true, error: String(err) }};
                        }}
                    }})()
                    """
                    cross_res = _cdp(
                        "Runtime.evaluate",
                        {"expression": cross_js, "awaitPromise": True, "returnByValue": True},
                    )
                    assert cross_res["result"]["result"]["value"]["blocked"] is True
            finally:
                edge_proc.terminate()
                edge_proc.wait(timeout=5)
    finally:
        srv_api.should_exit = True
        srv_evil.should_exit = True
        t_api.join(timeout=5)
        t_evil.join(timeout=5)
