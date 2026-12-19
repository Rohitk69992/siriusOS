from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
import httpx
import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import Engine, select, text
import uvicorn
from websockets.sync.client import connect as ws_connect

from app.auth.password import Argon2PasswordService
from app.auth.rate_limits import acquire_verification_slot
from app.auth.service import change_owner_password, initialize_owner
from app.core.config import AppSecuritySettings, DatabaseSettings
from app.core.exceptions import RateLimitExceededError
from app.database.session import create_session_factory, verify_database_role_privileges
from app.domains import notes_service
from app.domains.html_sanitizer import sanitize_rich_html, strip_html_to_text
from app.main import create_app
from app.models.knowledge import InboxItem, Resource
from app.models.notes import Note, NoteRevision
from app.models.owner import AuthRateLimitBucket, Owner, SecurityEvent
from app.models.workspace import WorkspaceEntity

TEST_PASSPHRASE = "sirius-phase231-hardening-passphrase-2026!"


async def _unlock_owner(
    app_engine: Engine,
    client: httpx.AsyncClient,
    password: str = TEST_PASSPHRASE,
) -> str:
    sf = create_session_factory(app_engine)
    sec = AppSecuritySettings(environment="test")
    initialize_owner(
        sf,
        username="owner",
        display_name="Hardening Owner",
        password=password,
        confirm_password=password,
        password_service=Argon2PasswordService(sec),
        settings=sec,
    )
    csrf_pre = (await client.get("/api/v1/auth/csrf")).json()["csrf_token"]
    unlock_resp = await client.post(
        "/api/v1/auth/unlock",
        json={"password": password},
        headers={"X-CSRF-Token": csrf_pre},
    )
    assert unlock_resp.status_code == 200
    return unlock_resp.json()["csrf_token"]


@pytest.mark.anyio
async def test_password_change_rate_limiting_and_slot_release(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    sec = AppSecuritySettings(
        environment="test",
        rate_limit_password_change_max_failures=3,
        rate_limit_base_cooldown_seconds=10,
    )
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    sf = create_session_factory(app_engine)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        csrf = await _unlock_owner(app_engine, client)
        hdrs = {"X-CSRF-Token": csrf}

        # Policy failure AFTER valid current password must NOT leak pending_attempts
        weak_new = await client.post(
            "/api/v1/auth/password",
            json={
                "current_password": TEST_PASSPHRASE,
                "new_password": "short",
                "confirm_password": "short",
            },
            headers=hdrs,
        )
        assert weak_new.status_code == 422

        with sf() as db:
            pw_buckets = list(
                db.scalars(
                    select(AuthRateLimitBucket).where(
                        AuthRateLimitBucket.bucket_key.like("pw_change:%")
                    )
                ).all()
            )
            assert all(b.pending_attempts == 0 for b in pw_buckets)

        # Repeated wrong current_password attempts trigger 429 BEFORE unbounded Argon2id abuse
        for _ in range(3):
            bad = await client.post(
                "/api/v1/auth/password",
                json={
                    "current_password": "wrong-current-password-123456",
                    "new_password": "new-strong-passphrase-2026-ok",
                    "confirm_password": "new-strong-passphrase-2026-ok",
                },
                headers=hdrs,
            )
            assert bad.status_code == 401

        throttled = await client.post(
            "/api/v1/auth/password",
            json={
                "current_password": TEST_PASSPHRASE,
                "new_password": "new-strong-passphrase-2026-ok",
                "confirm_password": "new-strong-passphrase-2026-ok",
            },
            headers=hdrs,
        )
        assert throttled.status_code == 429
        assert throttled.json()["code"] == "rate_limit_exceeded"
        assert int(throttled.headers.get("retry-after", "0")) >= 1

        with sf() as db:
            ev_types = list(
                db.scalars(
                    select(SecurityEvent.event_type).where(
                        SecurityEvent.event_type.in_(
                            ["password_change_failed", "password_change_rate_limited"]
                        )
                    )
                ).all()
            )
            assert "password_change_failed" in ev_types
            assert "password_change_rate_limited" in ev_types
            buckets = list(
                db.scalars(
                    select(AuthRateLimitBucket).where(
                        AuthRateLimitBucket.bucket_key.like("pw_change:%")
                    )
                ).all()
            )
            assert any(b.locked_until is not None for b in buckets)
            assert all(b.pending_attempts == 0 for b in buckets)


@pytest.mark.anyio
async def test_production_config_and_startup_safety_checks(
    clean_test_db: None,
    app_engine: Engine,
    migrator_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    # Low-entropy repeated character secret rejected in production
    with pytest.raises(ValidationError, match="entropy|diversity"):
        AppSecuritySettings(
            environment="production",
            csrf_secret_key=SecretStr("Z" * 40),
            trusted_hosts=["sirius.local"],
            allowed_origins=["https://sirius.local"],
        )

    # 0.0.0.0 host/origin rejected in production
    with pytest.raises(ValidationError, match="0.0.0.0"):
        AppSecuritySettings(
            environment="production",
            csrf_secret_key=SecretStr("k8!mP#2xQ9vL4nR7tW1zY6bF3cH5jN0sD"),
            trusted_hosts=["0.0.0.0"],
            allowed_origins=["https://sirius.local"],
        )

    valid_prod_sec = AppSecuritySettings(
        environment="production",
        csrf_secret_key=SecretStr("k8!mP#2xQ9vL4nR7tW1zY6bF3cH5jN0sD"),
        trusted_hosts=["sirius.local"],
        allowed_origins=["https://sirius.local"],
    )

    # db_echo=True rejected fail-fast in production create_app
    echo_db_cfg = test_settings.model_copy(update={"db_echo": True})
    with pytest.raises(RuntimeError, match="SIRIUSOS_DB_ECHO"):
        create_app(db_settings=echo_db_cfg, security_settings=valid_prod_sec, engine=app_engine)

    # Least-privilege runtime role inspection passes for siriusos_app
    privs = verify_database_role_privileges(app_engine)
    assert privs["rolsuper"] is False
    assert privs["rolbypassrls"] is False
    assert privs["rolcreaterole"] is False
    assert privs["rolcreatedb"] is False

    # Production lifespan rejects a superuser/BYPASSRLS role fail-fast
    with migrator_engine.connect() as conn:
        is_super = bool(
            conn.execute(
                text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
            ).scalar_one()
        )
    if is_super:
        prod_app = create_app(
            db_settings=test_settings,
            security_settings=valid_prod_sec,
            engine=migrator_engine,
        )
        with pytest.raises(RuntimeError, match="superuser"):
            async with prod_app.router.lifespan_context(prod_app):
                pass
    else:
        # Mock privilege check to assert lifespan startup guard directly even if test migrator is non-super
        import app.main as main_mod

        orig_fn = main_mod.verify_database_role_privileges
        try:
            main_mod.verify_database_role_privileges = lambda _eng: {
                "user": "postgres",
                "rolsuper": True,
                "rolbypassrls": False,
                "rolcreaterole": False,
                "rolcreatedb": False,
            }
            prod_app = create_app(
                db_settings=test_settings,
                security_settings=valid_prod_sec,
                engine=app_engine,
            )
            with pytest.raises(RuntimeError, match="superuser"):
                async with prod_app.router.lifespan_context(prod_app):
                    pass
        finally:
            main_mod.verify_database_role_privileges = orig_fn


@pytest.mark.anyio
async def test_route_method_head_trailing_slash_and_streaming_body_limits(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    sec = AppSecuritySettings(
        environment="test",
        max_auth_request_bytes=2048,
        max_api_request_bytes=65536,
    )
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        # 1) Exhaustively verify EVERY protected OpenAPI GET route returns 401 when unauthenticated
        public_paths = {
            "/health",
            "/api/v1/health",
            "/api/v1/auth/status",
            "/api/v1/auth/csrf",
        }
        dummy_id = str(uuid.uuid4())
        checked_routes = 0
        spec = app.openapi()
        for raw_path, methods_map in spec["paths"].items():
            if raw_path in public_paths:
                continue
            if "get" in methods_map:
                resolved = raw_path
                for param in (
                    "collection_id",
                    "resource_id",
                    "inbox_id",
                    "note_id",
                    "attachment_id",
                    "task_id",
                    "project_id",
                    "goal_id",
                    "event_id",
                    "track_id",
                    "topic_id",
                    "database_id",
                    "revision_id",
                    "session_id",
                    "milestone_id",
                    "log_id",
                    "experiment_id",
                    "activity_id",
                    "question_id",
                    "tag_id",
                ):
                    resolved = resolved.replace(f"{{{param}}}", dummy_id)
                resolved = (
                    resolved.replace("{entity_type}", "note")
                    .replace("{entity_id}", dummy_id)
                    .replace("{period_type}", "weekly")
                    .replace("{period_key}", "2026-12-W")
                    .replace("{view_id}", dummy_id)
                    .replace("{property_key}", "p-title")
                    .replace("{record_id}", dummy_id)
                    .replace("{view_key}", "v-main")
                )
                resp = await client.get(resolved)
                assert resp.status_code == 401, f"Unauthenticated GET {resolved} returned {resp.status_code}"
                checked_routes += 1
        assert checked_routes >= 40

        # 2) HEAD & trailing-slash route leakage prevention
        head_resp = await client.head("/api/v1/notes")
        assert head_resp.status_code in {401, 405}
        assert head_resp.status_code != 200

        slash_resp = await client.get("/api/v1/notes/", follow_redirects=False)
        assert slash_resp.status_code == 404
        assert "location" not in {k.lower() for k in slash_resp.headers.keys()}

        # 3) Unauthenticated chunked oversized stream fails closed at 401 BEFORE reading oversized stream
        async def chunk_stream_huge():
            for _ in range(10):
                yield b"a" * 16384

        unauth_stream = await client.post(
            "/api/v1/notes",
            content=chunk_stream_huge(),
            headers={"Content-Type": "application/json"},
        )
        assert unauth_stream.status_code == 401

        import re
        mutations = [(method, re.sub(r"{[^}]+}", dummy_id, path))
                     for path, methods in spec["paths"].items()
                     if path not in ("/api/v1/auth/setup", "/api/v1/auth/unlock")
                     for method in methods if method in {"post", "put", "patch", "delete"}]
        for method, path in mutations:
            assert (await client.request(method,path)).status_code == 401, (method,path)
        csrf = await _unlock_owner(app_engine, client)
        hdrs = {"X-CSRF-Token": csrf}
        for method, path in mutations:
            assert (await client.request(method,path)).status_code == 403, (method,path)
            assert (await client.request(method,path,headers={**hdrs,"Origin":"https://invalid.example"})).status_code == 403, (method,path)

        # 4) Authenticated chunked request WITHOUT Content-Type rejected with 415
        async def small_stream():
            yield b'{"title": "chunked no ct"}'

        no_ct_chunked = await client.post("/api/v1/notes", content=small_stream(), headers=hdrs)
        assert no_ct_chunked.status_code == 415

        # 5) Authenticated chunked JSON exceeding 65536 bytes aborts mid-stream with 413 + security headers
        auth_oversize = await client.post(
            "/api/v1/notes",
            content=chunk_stream_huge(),
            headers={**hdrs, "Content-Type": "application/json"},
        )
        assert auth_oversize.status_code == 413
        assert auth_oversize.json()["code"] == "payload_too_large"
        assert auth_oversize.headers.get("x-content-type-options") == "nosniff"
        assert auth_oversize.headers.get("cache-control") == "no-store"

        # 6) Upload rejects JSON and respects the request limit
        up_415 = await client.post("/api/v1/attachments/upload", json={}, headers=hdrs)
        assert up_415.status_code == 415

        # 7) Excessive JSON nesting depth rejected cleanly with 422
        nested: dict[str, object] = {"leaf": 1}
        for _ in range(40):
            nested = {"child": nested}
        deep_resp = await client.post(
            "/api/v1/databases",
            json={
                "name": "Deep Nest",
                "properties": [{"id": "c1", "name": "C1", "type": "text"}],
                "records": [{"values": {"c1": "ok"}, "sortOrder": 0}],
                "views": [],
            },
            headers=hdrs,
        )
        assert deep_resp.status_code == 201
        db_id = deep_resp.json()["id"]
        deep_cell = await client.post(
            f"/api/v1/databases/{db_id}/records",
            json={"values": {"c1": nested}},
            headers=hdrs,
        )
        assert deep_cell.status_code == 422


@pytest.mark.anyio
async def test_rich_text_details_katex_mathml_and_xss_neutralization(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    sec = AppSecuritySettings(environment="test")
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    transport = httpx.ASGITransport(app=app)

    rich_payload = (
        '<details open ontoggle="alert(1)">'
        '<summary onclick="alert(1)">Collapsible Math &amp; Evidence</summary>'
        '<p>Formula <span data-type="inline-math" data-latex="E = mc^2"></span></p>'
        '<math xmlns="http://www.w3.org/1998/Math/MathML" href="javascript:alert(1)">'
        '<mrow><msup><mi>E</mi><mn>2</mn></msup></mrow>'
        '<annotation-xml encoding="text/html"><img src=x onerror="alert(1)"></annotation-xml>'
        "</math>"
        '<p>AfterMath</p>'
        '<img src="https://example.com/diagram.png" alt="Arch" onerror="alert(1)">'
        '<img src="data:text/html,<script>alert(1)</script>" alt="BadData">'
        '<img src="//evil.com/leak.png" alt="ProtoRel">'
        '<pre><code>&lt;script&gt;alert("escaped")&lt;/script&gt;</code></pre>'
        '<!--<img src="--><img src=x onerror=alert(1)>'
        '<svg><script>window.__xss=1</script></svg><p>AfterSvg</p>'
        '<a href="&#106;avascript&#x3a;alert(1)">badlink</a>'
        '<a href="https://example.com/spec" target="_blank">goodlink</a>'
        "</details>"
    )

    clean = sanitize_rich_html(rich_payload)
    assert "<details open>" in clean
    assert "<summary>Collapsible Math" in clean
    assert 'data-latex="E = mc^2"' in clean
    assert "<math xmlns=\"http://www.w3.org/1998/Math/MathML\">" in clean
    assert "annotation-xml" not in clean.lower()
    assert "onerror" not in clean.lower()
    assert "onclick" not in clean.lower()
    assert "ontoggle" not in clean.lower()
    assert "javascript:" not in clean.lower()
    assert "data:text/html" not in clean.lower()
    assert "//evil.com" not in clean.lower()
    assert "<svg" not in clean.lower()
    assert "window.__xss" not in clean.lower()
    assert "<p>AfterMath</p>" in clean
    assert "<p>AfterSvg</p>" in clean
    assert '<img src="https://example.com/diagram.png" alt="Arch">' in clean
    assert '&lt;script&gt;alert("escaped")&lt;/script&gt;' in clean
    assert '<a href="https://example.com/spec" target="_blank" rel="noopener noreferrer">goodlink</a>' in clean
    assert strip_html_to_text(clean)

    # Persist via API and verify real headless Edge Chromium DOM executes ZERO scripts
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        csrf = await _unlock_owner(app_engine, client)
        hdrs = {"X-CSRF-Token": csrf}
        created = await client.post(
            "/api/v1/notes",
            json={"title": "Rich Text Security Note", "contentHtml": rich_payload},
            headers=hdrs,
        )
        assert created.status_code == 201
        persisted_html = created.json()["contentHtml"]

    edge_exe = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    disposable = os.name == "posix" and os.environ.get("SIRIUSOS_DISPOSABLE_CLUSTER") == "1"
    if disposable:
        edge_exe = "/usr/bin/chromium-headless-shell"
    assert Path(edge_exe).exists(), "Microsoft Edge Chromium executable required for DOM XSS test"

    def _free_port() -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return int(s.getsockname()[1])

    web_port = _free_port()
    cdp_port = _free_port()
    probe_app = FastAPI()

    @probe_app.get("/xss-probe", response_class=HTMLResponse)
    def xss_probe_page() -> str:
        return (
            "<!doctype html><html><body>"
            "<script>window.__xssExecuted = false; window.alert = function() { window.__xssExecuted = true; };</script>"
            f'<div id="note-render">{persisted_html}</div>'
            "</body></html>"
        )

    srv = uvicorn.Server(uvicorn.Config(probe_app, host="127.0.0.1", port=web_port, log_level="warning"))
    t_srv = threading.Thread(target=srv.run, daemon=True)
    t_srv.start()
    try:
        with httpx.Client(trust_env=False) as hc:
            for _ in range(40):
                try:
                    if hc.get(f"http://127.0.0.1:{web_port}/xss-probe", timeout=0.5).status_code == 200:
                        break
                except Exception:
                    time.sleep(0.1)

        with tempfile.TemporaryDirectory() as user_data_dir:
            edge_proc = subprocess.Popen(
                [
                    edge_exe,
                    *(["--no-sandbox"] if disposable else ["--headless=new"]),
                    "--disable-gpu",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--no-proxy-server",
                    f"--user-data-dir={user_data_dir}",
                    f"--remote-debugging-port={cdp_port}",
                    "--remote-allow-origins=*",
                    f"http://127.0.0.1:{web_port}/xss-probe",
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
                                (t for t in targets if t.get("type") == "page" and "/xss-probe" in t.get("url", "")),
                                None,
                            )
                            if page and page.get("webSocketDebuggerUrl"):
                                ws_url = page["webSocketDebuggerUrl"].replace("127.0.0.1", "localhost")
                                break
                        except Exception:
                            time.sleep(0.15)
                assert ws_url is not None
                with ws_connect(ws_url, open_timeout=5, proxy=None) as ws:
                    ws.send(json.dumps({"id": 1, "method": "Runtime.enable"}))
                    ws.recv()
                    time.sleep(0.2)
                    expr = (
                        "JSON.stringify({"
                        "xss: Boolean(window.__xssExecuted),"
                        "summary: (document.querySelector('details summary')?.textContent || ''),"
                        "mathCount: document.querySelectorAll('math mrow msup').length,"
                        "codeText: (document.querySelector('code')?.textContent || '')"
                        "})"
                    )
                    ws.send(
                        json.dumps(
                            {
                                "id": 2,
                                "method": "Runtime.evaluate",
                                "params": {"expression": expr, "returnByValue": True},
                            }
                        )
                    )
                    raw_val: str | None = None
                    for _ in range(20):
                        msg = json.loads(ws.recv())
                        if msg.get("id") == 2:
                            raw_val = msg["result"]["result"]["value"]
                            break
                    assert raw_val is not None
                    dom_state = json.loads(raw_val)
                    assert dom_state["xss"] is False
                    assert dom_state["summary"] == "Collapsible Math & Evidence"
                    assert dom_state["mathCount"] == 1
                    assert dom_state["codeText"] == '<script>alert("escaped")</script>'
            finally:
                edge_proc.terminate()
                edge_proc.wait(timeout=10)
    finally:
        srv.should_exit = True
        t_srv.join(timeout=5)


@pytest.mark.anyio
async def test_strict_preconditions_child_bumps_and_conditional_delete(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    sec = AppSecuritySettings(environment="test")
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        csrf = await _unlock_owner(app_engine, client)
        hdrs = {"X-CSRF-Token": csrf}

        tag = (await client.post("/api/v1/tags", json={"name": "Concurrency"}, headers=hdrs)).json()
        note = (await client.post("/api/v1/notes", json={"title": "Versioned Note"}, headers=hdrs)).json()
        task = (await client.post("/api/v1/tasks", json={"title": "Versioned Task"}, headers=hdrs)).json()
        proj = (await client.post("/api/v1/projects", json={"name": "Versioned Project"}, headers=hdrs)).json()
        goal = (await client.post("/api/v1/goals", json={"title": "Versioned Goal"}, headers=hdrs)).json()
        col = (await client.post("/api/v1/collections", json={"name": "Versioned Col"}, headers=hdrs)).json()
        res = (await client.post("/api/v1/resources", json={"url": "https://example.com/v"}, headers=hdrs)).json()
        ev = (
            await client.post(
                "/api/v1/calendar/events",
                json={"title": "Versioned Event", "date": "2026-12-20"},
                headers=hdrs,
            )
        ).json()
        tr = (
            await client.post(
                "/api/v1/learning/tracks",
                json={
                    "name": "Versioned Track",
                    "modules": [{"title": "Mod 1", "topics": [{"title": "Top 1"}]}],
                },
                headers=hdrs,
            )
        ).json()
        mod_id = tr["modules"][0]["id"]
        top_id = tr["modules"][0]["topics"][0]["id"]
        cdb = (
            await client.post(
                "/api/v1/databases",
                json={
                    "name": "Versioned DB",
                    "properties": [{"id": "c-txt", "name": "Txt", "type": "text"}],
                    "records": [{"values": {"c-txt": "init"}}],
                },
                headers=hdrs,
            )
        ).json()
        rec_id = cdb["records"][0]["id"]

        # 1) Missing precondition -> 428 across all mutable endpoints
        for method, path, body in (
            ("PATCH", f"/api/v1/notes/{note['id']}", {"title": "NoVer"}),
            ("PATCH", f"/api/v1/tasks/{task['id']}", {"title": "NoVer"}),
            ("PATCH", f"/api/v1/projects/{proj['id']}", {"name": "NoVer"}),
            ("PATCH", f"/api/v1/goals/{goal['id']}", {"title": "NoVer"}),
            ("PATCH", f"/api/v1/collections/{col['id']}", {"name": "NoVer"}),
            ("PATCH", f"/api/v1/resources/{res['id']}", {"title": "NoVer"}),
            ("PATCH", f"/api/v1/calendar/events/{ev['id']}", {"title": "NoVer"}),
            ("PATCH", f"/api/v1/learning/tracks/{tr['id']}", {"name": "NoVer"}),
            ("PATCH", f"/api/v1/learning/tracks/{tr['id']}/modules/{mod_id}", {"title": "NoVer"}),
            ("PATCH", f"/api/v1/learning/topics/{top_id}", {"title": "NoVer"}),
            ("PATCH", f"/api/v1/revisions/{top_id}/schedule", {"revisionIntervalDays": 5}),
            ("PATCH", f"/api/v1/databases/{cdb['id']}", {"name": "NoVer"}),
            ("PATCH", f"/api/v1/databases/{cdb['id']}/records/{rec_id}", {"values": {"c-txt": "x"}}),
            ("PUT", f"/api/v1/databases/{cdb['id']}/records/{rec_id}/cells/c-txt", {"value": "x"}),
            ("PATCH", "/api/v1/preferences", {"ownerName": "NoVer"}),
            ("PUT", "/api/v1/preferences", {"ownerName": "NoVer"}),
            ("PUT", "/api/v1/scratchpad", {"content": "NoVer"}),
        ):
            r428 = await client.request(method, path, json=body, headers=hdrs)
            assert r428.status_code == 428, f"Expected 428 for {method} {path}, got {r428.status_code}"
            assert r428.json()["code"] == "precondition_required"
            assert "etag" in {k.lower() for k in r428.headers.keys()}

        # 2) Contradictory If-Match vs expectedVersion -> 422; stale expectedVersion -> 409; stale If-Match -> 412
        r422 = await client.patch(
            f"/api/v1/notes/{note['id']}",
            json={"title": "Mismatch", "expectedVersion": 2},
            headers={**hdrs, "If-Match": '"1"'},
        )
        assert r422.status_code == 422

        r409 = await client.patch(
            f"/api/v1/notes/{note['id']}",
            json={"title": "StaleBody", "expectedVersion": 99},
            headers=hdrs,
        )
        assert r409.status_code == 409

        # 3) Relation-only / tag-only / milestone-only updates bump version atomically by +1 (NEVER +0 or +2)
        n_tag_only = await client.patch(
            f"/api/v1/notes/{note['id']}",
            json={"tagIds": [tag["id"]]},
            headers={**hdrs, "If-Match": '"1"'},
        )
        assert n_tag_only.status_code == 200
        assert n_tag_only.json()["version"] == 2
        assert n_tag_only.headers.get("etag") == '"2"'

        n_scalar_and_rel = await client.patch(
            f"/api/v1/notes/{note['id']}",
            json={"title": "Scalar+Tag", "linkedResourceIds": [res["id"]]},
            headers={**hdrs, "If-Match": '"2"'},
        )
        assert n_scalar_and_rel.status_code == 200
        assert n_scalar_and_rel.json()["version"] == 3  # Strictly +1, not +2

        p_ms = await client.post(
            f"/api/v1/projects/{proj['id']}/milestones",
            json={"title": "MS 1"},
            headers={**hdrs, "If-Match": '"1"'},
        )
        assert p_ms.status_code == 201 and p_ms.json()["version"] == 2

        # 4) Concurrent topic/module/record/cell/preferences races
        mod_r1, mod_r2 = await asyncio.gather(
            client.patch(
                f"/api/v1/learning/tracks/{tr['id']}/modules/{mod_id}",
                json={"title": "Mod A"},
                headers={**hdrs, "If-Match": '"1"'},
            ),
            client.patch(
                f"/api/v1/learning/tracks/{tr['id']}/modules/{mod_id}",
                json={"title": "Mod B"},
                headers={**hdrs, "If-Match": '"1"'},
            ),
        )
        assert sorted([mod_r1.status_code, mod_r2.status_code]) == [200, 412]

        rec_r1, rec_r2 = await asyncio.gather(
            client.put(
                f"/api/v1/databases/{cdb['id']}/records/{rec_id}/cells/c-txt",
                json={"value": "race-a"},
                headers={**hdrs, "If-Match": '"1"'},
            ),
            client.put(
                f"/api/v1/databases/{cdb['id']}/records/{rec_id}/cells/c-txt",
                json={"value": "race-b"},
                headers={**hdrs, "If-Match": '"1"'},
            ),
        )
        assert sorted([rec_r1.status_code, rec_r2.status_code]) == [200, 412]

        # 5) Conditional DELETE enforces If-Match when provided
        del_stale = await client.delete(
            f"/api/v1/notes/{note['id']}",
            headers={**hdrs, "If-Match": '"2"'},
        )
        assert del_stale.status_code == 412
        del_ok = await client.delete(
            f"/api/v1/notes/{note['id']}",
            headers={**hdrs, "If-Match": '"3"'},
        )
        assert del_ok.status_code == 200
        assert del_ok.json()["deletedAt"] is not None


@pytest.mark.anyio
async def test_atomic_transaction_rollback_on_mid_txn_failure(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sec = AppSecuritySettings(environment="test")
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    sf = create_session_factory(app_engine)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)

    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        csrf = await _unlock_owner(app_engine, client)
        hdrs = {"X-CSRF-Token": csrf}

        # Inject crash inside create_note AFTER WorkspaceEntity + Note + NoteRevision flushes
        def boom(*_args, **_kwargs):
            raise RuntimeError("Simulated mid-transaction crash")

        monkeypatch.setattr(notes_service, "record_activity", boom)
        fail_resp = await client.post(
            "/api/v1/notes",
            json={"title": "Must Roll Back"},
            headers=hdrs,
        )
        assert fail_resp.status_code == 500

    with sf() as db:
        assert list(db.scalars(select(Note)).all()) == []
        assert list(db.scalars(select(NoteRevision)).all()) == []
        assert list(db.scalars(select(WorkspaceEntity)).all()) == []


@pytest.mark.anyio
async def test_concurrent_cycles_idempotency_empty_options_and_trash_races(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    sec = AppSecuritySettings(environment="test")
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        csrf = await _unlock_owner(app_engine, client)
        hdrs = {"X-CSRF-Token": csrf}

        # 1) Concurrent mutual learning track prerequisite cycles & goal cycles -> [200, 422]
        lt1 = (await client.post("/api/v1/learning/tracks", json={"name": "T1"}, headers=hdrs)).json()
        lt2 = (await client.post("/api/v1/learning/tracks", json={"name": "T2"}, headers=hdrs)).json()
        p1, p2 = await asyncio.gather(
            client.patch(
                f"/api/v1/learning/tracks/{lt1['id']}",
                json={"prerequisiteTrackIds": [lt2["id"]]},
                headers={**hdrs, "If-Match": '"1"'},
            ),
            client.patch(
                f"/api/v1/learning/tracks/{lt2['id']}",
                json={"prerequisiteTrackIds": [lt1["id"]]},
                headers={**hdrs, "If-Match": '"1"'},
            ),
        )
        assert sorted([p1.status_code, p2.status_code]) == [200, 422]

        g1 = (await client.post("/api/v1/goals", json={"title": "G1"}, headers=hdrs)).json()
        g2 = (await client.post("/api/v1/goals", json={"title": "G2"}, headers=hdrs)).json()
        gr1, gr2 = await asyncio.gather(
            client.patch(
                f"/api/v1/goals/{g1['id']}",
                json={"parentGoalId": g2["id"]},
                headers={**hdrs, "If-Match": '"1"'},
            ),
            client.patch(
                f"/api/v1/goals/{g2['id']}",
                json={"parentGoalId": g1["id"]},
                headers={**hdrs, "If-Match": '"1"'},
            ),
        )
        assert sorted([gr1.status_code, gr2.status_code]) == [200, 422]

        # 2) Concurrent identical Idempotency-Key race + different payload conflict (409)
        now = datetime.now(timezone.utc)
        focus_body = {
            "title": "Race Focus",
            "focusDurationMinutes": 25,
            "breakDurationMinutes": 5,
            "startedAt": (now - timedelta(minutes=25)).isoformat(),
            "endedAt": now.isoformat(),
            "elapsedSeconds": 1500,
            "status": "completed",
        }
        idem_hdrs = {**hdrs, "Idempotency-Key": "focus-race-key-1"}
        f1, f2 = await asyncio.gather(
            client.post("/api/v1/focus/sessions", json=focus_body, headers=idem_hdrs),
            client.post("/api/v1/focus/sessions", json=focus_body, headers=idem_hdrs),
        )
        assert sorted([f1.status_code, f2.status_code]) == [201, 201]
        assert f1.json()["id"] == f2.json()["id"]

        conflict_idem = await client.post(
            "/api/v1/focus/sessions",
            json={**focus_body, "title": "Altered Payload"},
            headers=idem_hdrs,
        )
        assert conflict_idem.status_code == 409

        # 3) Custom DB empty options=[] select/multi_select rejection (no falsy bypass)
        cdb_empty_opts = (
            await client.post(
                "/api/v1/databases",
                json={
                    "name": "Strict Options DB",
                    "properties": [
                        {"id": "s1", "name": "Status", "type": "select", "options": []},
                        {"id": "m1", "name": "Tags", "type": "multi_select", "options": []},
                    ],
                },
                headers=hdrs,
            )
        ).json()
        bad_sel = await client.post(
            f"/api/v1/databases/{cdb_empty_opts['id']}/records",
            json={"values": {"s1": "NotDefinedOption"}},
            headers=hdrs,
        )
        assert bad_sel.status_code == 422
        bad_msel = await client.post(
            f"/api/v1/databases/{cdb_empty_opts['id']}/records",
            json={"values": {"m1": ["NotDefinedOption"]}},
            headers=hdrs,
        )
        assert bad_msel.status_code == 422

        # 4) Concurrent Trash restore race returns [200, 409] + detaches trashed parent project
        trashed_proj = (
            await client.post("/api/v1/projects", json={"name": "Parent Proj"}, headers=hdrs)
        ).json()
        task_with_proj = (
            await client.post(
                "/api/v1/tasks",
                json={"title": "Task With Trashed Parent", "projectId": trashed_proj["id"]},
                headers=hdrs,
            )
        ).json()
        deleted_task = (await client.delete(f"/api/v1/tasks/{task_with_proj['id']}", headers={**hdrs, "If-Match": str(task_with_proj["version"])})).json()
        await client.delete(f"/api/v1/projects/{trashed_proj['id']}", headers={**hdrs, "If-Match": str(trashed_proj["version"])})

        rr1, rr2 = await asyncio.gather(
            client.post(f"/api/v1/trash/task/{task_with_proj['id']}/restore", headers={**hdrs, "If-Match": str(deleted_task["version"])}),
            client.post(f"/api/v1/trash/task/{task_with_proj['id']}/restore", headers={**hdrs, "If-Match": str(deleted_task["version"])}),
        )
        assert sorted([rr1.status_code, rr2.status_code]) == [200, 409]
        winner = rr1 if rr1.status_code == 200 else rr2
        loser = rr2 if rr1.status_code == 200 else rr1
        assert loser.json()["code"] == "already_restored"
        assert "projectId" in winner.json()["adjustedFields"]
        restored_task = (await client.get(f"/api/v1/tasks/{task_with_proj['id']}")).json()
        assert restored_task["projectId"] is None
