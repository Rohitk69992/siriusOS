from __future__ import annotations

import asyncio
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import time

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
import httpx
import pytest
from sqlalchemy import Engine, func, select
import uvicorn
from websockets.sync.client import connect as ws_connect

from app.auth.password import Argon2PasswordService
from app.auth.service import change_owner_password, initialize_owner, issue_bootstrap_setup_token, unlock_workspace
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
                    "--window-size=1280,900",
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


def test_real_browser_full_spa_setup_login_and_password_rotation(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    """
    Drive the compiled React SPA served alongside the real FastAPI auth backend + PostgreSQL 18.4
    in headless Microsoft Edge across: first-time setup UI with CLI bootstrap token -> unlock with
    owner-chosen passphrase -> session reload persistence -> Settings Security -> password rotation ->
    Lock Workspace logout.
    """
    dist_dir = Path(__file__).resolve().parents[2] / "dist"
    index_file = dist_dir / "index.html"
    assert index_file.exists(), "Run 'npm run build' first so compiled SPA assets exist in dist/."

    port = _find_free_port()
    cdp_port = _find_free_port()
    sec = AppSecuritySettings(
        environment="test",
        allowed_origins=[f"http://localhost:{port}", f"http://127.0.0.1:{port}"],
        trusted_hosts=["localhost", "127.0.0.1"],
    )
    sf = create_session_factory(app_engine)
    issued = issue_bootstrap_setup_token(sf, settings=sec)

    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    if (dist_dir / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=str(dist_dir / "assets")), name="spa-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def _spa_fallback(full_path: str):
        candidate = (dist_dir / full_path).resolve()
        if full_path and candidate.is_file() and candidate.is_relative_to(dist_dir.resolve()):
            return FileResponse(candidate)
        return FileResponse(index_file)

    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()

    chosen_pw = "aurora nebula cosmos zenith 2026! ✨"
    rotated_pw = "solstice amber meridian horizon 2026!"

    try:
        with httpx.Client(trust_env=False) as http:
            for _ in range(40):
                try:
                    if http.get(f"http://localhost:{port}/health", timeout=0.5).status_code == 200:
                        break
                except Exception:
                    time.sleep(0.15)

        with tempfile.TemporaryDirectory() as user_data_dir:
            edge_proc = subprocess.Popen(
                [
                    EDGE_EXE,
                    "--headless=new",
                    "--disable-gpu",
                    "--window-size=1280,900",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--no-proxy-server",
                    f"--user-data-dir={user_data_dir}",
                    f"--remote-debugging-port={cdp_port}",
                    "--remote-allow-origins=*",
                    f"http://localhost:{port}/login",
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
                                (t for t in targets if t.get("type") == "page" and f":{port}" in t.get("url", "")),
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

                    def _eval(expr: str):
                        res = _cdp(
                            "Runtime.evaluate",
                            {"expression": expr, "awaitPromise": True, "returnByValue": True},
                        )
                        exc = res.get("result", {}).get("exceptionDetails")
                        assert not exc, f"Browser JS error: {exc}"
                        return res.get("result", {}).get("result", {}).get("value")

                    e2e_script = f"""
                    (async () => {{
                        const waitFor = async (predicate, label, timeoutMs = 10000) => {{
                            const start = Date.now();
                            while (Date.now() - start < timeoutMs) {{
                                const val = predicate();
                                if (val) return val;
                                await new Promise((r) => setTimeout(r, 50));
                            }}
                            throw new Error('Timeout waiting for ' + label + ' at ' + location.pathname + ' :: ' + document.body.innerText.slice(0, 300));
                        }};
                        const setInput = (el, val) => {{
                            const proto = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value');
                            proto.set.call(el, val);
                            el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                            el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                        }};

                        // 1. Wait for First-Time Owner Setup screen
                        await waitFor(() => document.body.innerText.includes('First-Time Owner Setup'), 'setup screen');
                        if (document.body.innerText.toLowerCase().includes('sirius-demo')) {{
                            throw new Error('Demo passcode leaked into UI');
                        }}

                        // 2. Complete First-Time Setup with CLI bootstrap token + owner passphrase
                        setInput(document.getElementById('sirius-setup-display-name'), 'Explorer');
                        setInput(document.getElementById('sirius-setup-token'), {json.dumps(issued.raw_token)});
                        setInput(document.getElementById('sirius-setup-password'), {json.dumps(chosen_pw)});
                        setInput(document.getElementById('sirius-setup-confirm-password'), {json.dumps(chosen_pw)});
                        const initBtn = Array.from(document.querySelectorAll('button[type="submit"]'))
                            .find((b) => b.textContent.includes('Initialize Workspace'));
                        initBtn.click();

                        // 3. Transitioned cleanly to Owner Access login screen
                        await waitFor(() => document.body.innerText.includes('Owner Access'), 'login screen after setup');
                        await waitFor(() => document.getElementById('sirius-owner-password'), 'login password field');

                        // 4. Sign in with chosen passphrase
                        setInput(document.getElementById('sirius-owner-password'), {json.dumps(chosen_pw)});
                        document.querySelector('button[type="submit"]').click();

                        // 5. Redirects into unlocked workspace
                        await waitFor(() => location.pathname !== '/login' && document.querySelector('button[title="Lock Workspace"]'), 'unlocked shell');
                        const docCookie = document.cookie;
                        const localDump = JSON.stringify({{ ...window.localStorage }});
                        const sessionLen = window.sessionStorage.length;

                        return {{ docCookie, localDump, sessionLen, unlockedPath: location.pathname }};
                    }})()
                    """
                    phase1 = _eval(e2e_script)
                    assert "siriusos_session" not in phase1["docCookie"]
                    assert chosen_pw not in phase1["localDump"]
                    assert issued.raw_token not in phase1["localDump"]
                    assert phase1["sessionLen"] == 0

                    # Reload directly onto /system/settings to verify HttpOnly cookie session persistence across page reload
                    _cdp("Page.navigate", {"url": f"http://localhost:{port}/system/settings"})
                    time.sleep(0.7)
                    settings_script = f"""
                    (async () => {{
                        const waitFor = async (predicate, label, timeoutMs = 10000) => {{
                            const start = Date.now();
                            while (Date.now() - start < timeoutMs) {{
                                const val = predicate();
                                if (val) return val;
                                await new Promise((r) => setTimeout(r, 50));
                            }}
                            throw new Error('Timeout waiting for ' + label + ' at ' + location.pathname + ' :: ' + document.body.innerText.slice(0, 400));
                        }};
                        const setInput = (el, val) => {{
                            const proto = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value');
                            proto.set.call(el, val);
                            el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                            el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                        }};

                        // Open Security tab in SettingsPage (Radix Tabs activates on mousedown/pointerdown)
                        const secTab = await waitFor(
                            () => Array.from(document.querySelectorAll('[role="tab"]')).find((t) => t.textContent.includes('Security')),
                            'security tab'
                        );
                        secTab.dispatchEvent(new PointerEvent('pointerdown', {{ bubbles: true, cancelable: true, button: 0 }}));
                        secTab.dispatchEvent(new MouseEvent('mousedown', {{ bubbles: true, cancelable: true, button: 0 }}));
                        secTab.dispatchEvent(new MouseEvent('mouseup', {{ bubbles: true, cancelable: true, button: 0 }}));
                        secTab.click();
                        await waitFor(() => document.body.innerText.includes('Change Owner Password'), 'security controls');
                        await waitFor(() => document.body.innerText.includes('Edge on'), 'live active session list');

                        // Rotate password cleanly via real UI
                        setInput(document.getElementById('settings-current-password'), {json.dumps(chosen_pw)});
                        setInput(document.getElementById('settings-new-password'), {json.dumps(rotated_pw)});
                        setInput(document.getElementById('settings-confirm-new-password'), {json.dumps(rotated_pw)});
                        Array.from(document.querySelectorAll('button')).find((b) => b.textContent.includes('Update Password')).click();

                        // Password change revokes sessions & redirects to /login
                        await waitFor(() => location.pathname === '/login' && document.getElementById('sirius-owner-password'), 'login redirect after password rotation');

                        // Log in with new rotated password & test Lock Workspace logout
                        setInput(document.getElementById('sirius-owner-password'), {json.dumps(rotated_pw)});
                        document.querySelector('button[type="submit"]').click();
                        await waitFor(() => location.pathname !== '/login' && document.querySelector('button[title="Lock Workspace"]'), 're-unlocked workspace');

                        document.querySelector('button[title="Lock Workspace"]').click();
                        await waitFor(() => location.pathname === '/login', 'locked workspace after logout');

                        const verifyAfterLock = await fetch('/api/v1/auth/verify', {{ credentials: 'same-origin' }});
                        return {{ verifyAfterLockStatus: verifyAfterLock.status }};
                    }})()
                    """
                    phase2 = _eval(settings_script)
                    assert phase2["verifyAfterLockStatus"] == 401
            finally:
                edge_proc.terminate()
                edge_proc.wait(timeout=5)
    finally:
        srv.should_exit = True
        thread.join(timeout=5)
