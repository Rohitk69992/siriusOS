from __future__ import annotations

import uuid

import httpx
import pytest
from sqlalchemy import Engine, func, select

from app.auth.password import Argon2PasswordService
from app.auth.service import initialize_owner
from app.core.config import AppSecuritySettings, DatabaseSettings
from app.database.session import create_session_factory
from app.main import create_app
from app.models.workspace import WorkspaceEntity

TEST_PASSPHRASE = "aurora telescope obsidian cedar-horizon 2026!"


async def _init_and_unlock(
    app,
    app_engine: Engine,
    client: httpx.AsyncClient,
    sec: AppSecuritySettings | None = None,
) -> str:
    sf = create_session_factory(app_engine)
    hasher = Argon2PasswordService()
    initialize_owner(
        sf,
        username="owner",
        display_name="Owner",
        password=TEST_PASSPHRASE,
        confirm_password=TEST_PASSPHRASE,
        password_service=hasher,
        settings=sec or AppSecuritySettings(environment="test"),
    )

    csrf_pre = (await client.get("/api/v1/auth/csrf")).json()["csrf_token"]
    unlock = await client.post(
        "/api/v1/auth/unlock",
        json={"password": TEST_PASSPHRASE},
        headers={"X-CSRF-Token": csrf_pre},
    )
    assert unlock.status_code == 200
    return unlock.json()["csrf_token"]


@pytest.mark.anyio
async def test_api_csrf_media_type_cors_headers_and_body_limits(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    sec = AppSecuritySettings(
        environment="test",
        max_auth_request_bytes=8192,
        max_api_request_bytes=65_536,
        max_import_request_bytes=131_072,
    )
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        csrf = await _init_and_unlock(app, app_engine, client, sec)

        # Every mutating method requires CSRF token & safe origin
        for method, path, body in (
            ("POST", "/api/v1/collections", {"name": "Blocked"}),
            ("PATCH", f"/api/v1/collections/{uuid.uuid4()}", {"name": "Blocked"}),
            ("PUT", "/api/v1/scratchpad", {"content": "x"}),
            ("DELETE", f"/api/v1/notes/{uuid.uuid4()}", None),
            ("POST", "/api/v1/backup/export", None),
        ):
            r_no_csrf = await client.request(method, path, json=body)
            assert r_no_csrf.status_code == 403, f"Expected 403 missing CSRF on {method} {path}"
            assert r_no_csrf.headers.get("cache-control") == "no-store"

            r_bad_origin = await client.request(
                method,
                path,
                json=body,
                headers={"X-CSRF-Token": csrf, "Origin": "https://evil.example"},
            )
            assert r_bad_origin.status_code == 403

            r_cross_site = await client.request(
                method,
                path,
                json=body,
                headers={"X-CSRF-Token": csrf, "Sec-Fetch-Site": "cross-site"},
            )
            assert r_cross_site.status_code == 403

        # 415 Unsupported Media Type on non-JSON content-type
        r_plain = await client.post(
            "/api/v1/collections",
            content="plain text payload",
            headers={"X-CSRF-Token": csrf, "Content-Type": "text/plain"},
        )
        assert r_plain.status_code == 415
        err_415 = r_plain.json()
        assert err_415["status"] == 415
        assert err_415["code"] == "unsupported_media_type"
        assert "request_id" in err_415

        # Auth 8 KiB ceiling -> 413
        r_auth_big = await client.post(
            "/api/v1/auth/password",
            json={"current_password": TEST_PASSPHRASE, "new_password": "x" * 9000},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_auth_big.status_code == 413

        # Standard API 64 KiB ceiling -> 413 on notes
        r_api_big = await client.post(
            "/api/v1/notes",
            json={"title": "Big", "contentHtml": "<p>" + ("a" * 70_000) + "</p>"},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_api_big.status_code == 413

        # Higher import ceiling allows ~90 KiB on /imports/resources/preview -> 200, rejects >128 KiB -> 413
        urls_90k = "\n".join(f"https://example.com/item-{i:04d}" for i in range(2800))
        assert 65_536 < len(urls_90k) < 131_072
        r_import_ok = await client.post(
            "/api/v1/imports/resources/preview",
            json={"mode": "urls", "rawText": urls_90k},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_import_ok.status_code == 200

        r_import_too_big = await client.post(
            "/api/v1/imports/resources/preview",
            json={"mode": "urls", "rawText": "https://example.com/" + ("z" * 135_000)},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_import_too_big.status_code == 413

        # CORS preflight honors PATCH, If-Match, Idempotency-Key & exposes ETag
        preflight = await client.options(
            "/api/v1/notes",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "PATCH",
                "Access-Control-Request-Headers": "X-CSRF-Token, If-Match, Idempotency-Key",
            },
        )
        assert preflight.status_code == 200
        allowed_methods = preflight.headers.get("access-control-allow-methods", "")
        allowed_headers = preflight.headers.get("access-control-allow-headers", "").lower()
        assert "PATCH" in allowed_methods
        assert "if-match" in allowed_headers
        assert "idempotency-key" in allowed_headers

        # Request ID echo + Cache-Control: no-store
        r_meta = await client.get("/api/v1/workspace/meta", headers={"X-Request-ID": "req-audit-001"})
        assert r_meta.status_code == 200
        assert r_meta.headers.get("x-request-id") == "req-audit-001"
        assert r_meta.headers.get("cache-control") == "no-store"


@pytest.mark.anyio
async def test_api_mass_assignment_xss_sanitization_and_rollback_atomicity(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    sec = AppSecuritySettings(environment="test")
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    sf = create_session_factory(app_engine)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        csrf = await _init_and_unlock(app, app_engine, client)
        hdrs = {"X-CSRF-Token": csrf}

        # Mass assignment rejection (extra="forbid" blocks protected columns)
        bad_note = await client.post(
            "/api/v1/notes",
            json={
                "title": "Injected",
                "contentHtml": "<p>ok</p>",
                "id": str(uuid.uuid4()),
                "version": 99,
            },
            headers=hdrs,
        )
        assert bad_note.status_code == 422
        err_json = bad_note.json()
        assert {"type", "title", "status", "detail", "code", "request_id"}.issubset(err_json.keys())
        assert "SELECT" not in err_json["detail"] and "postgres" not in err_json["detail"].lower()

        # Stored XSS neutralization in Notes + safe href sanitization
        xss_html = (
            '<div><h1>Plan</h1><script>alert("xss")</script>'
            '<p onclick="steal()">Click <a href="javascript:alert(1)">bad</a> '
            'and <a href="https://docs.python.org">good</a></p>'
            '<svg onload="alert(2)"><circle cx="5"/></svg></div>'
        )
        note_resp = await client.post(
            "/api/v1/notes",
            json={"title": "Security Note", "contentHtml": xss_html},
            headers=hdrs,
        )
        assert note_resp.status_code == 201
        note_data = note_resp.json()
        assert "<script" not in note_data["contentHtml"].lower()
        assert "onclick" not in note_data["contentHtml"].lower()
        assert "javascript:" not in note_data["contentHtml"].lower()
        assert "<svg" not in note_data["contentHtml"].lower()
        assert "https://docs.python.org" in note_data["contentHtml"]
        assert "alert(" not in note_data["plainText"]

        # Reject javascript:/data:/file: URLs and upgrade bare domains cleanly
        for dangerous in ("javascript:alert(1)", "data:text/html,<script>", "file:///etc/passwd"):
            r_bad_url = await client.post(
                "/api/v1/resources",
                json={"url": dangerous},
                headers=hdrs,
            )
            assert r_bad_url.status_code == 422

        r_bare = await client.post(
            "/api/v1/resources",
            json={"url": "arxiv.org/abs/2501.00001"},
            headers=hdrs,
        )
        assert r_bare.status_code == 201
        assert r_bare.json()["url"].startswith("https://arxiv.org/")

        # Mid-transaction rollback atomicity: failing tag reference AFTER registry insert leaves 0 orphans
        with sf() as db:
            count_before = db.scalar(select(func.count()).select_from(WorkspaceEntity))

        bad_ref_note = await client.post(
            "/api/v1/notes",
            json={"title": "Should Rollback", "tagIds": [str(uuid.uuid4())]},
            headers=hdrs,
        )
        assert bad_ref_note.status_code == 422

        bad_goal_proj = await client.post(
            "/api/v1/goals",
            json={"title": "Invalid Project Link", "projectIds": [str(uuid.uuid4())]},
            headers=hdrs,
        )
        assert bad_goal_proj.status_code == 422

        with sf() as db:
            count_after = db.scalar(select(func.count()).select_from(WorkspaceEntity))
            assert count_after == count_before
