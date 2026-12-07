from __future__ import annotations

from datetime import datetime, timezone
import statistics
import time

import httpx
import pytest
from sqlalchemy import Engine

from app.auth.password import Argon2PasswordService
from app.auth.service import initialize_owner
from app.core.config import AppSecuritySettings, DatabaseSettings
from app.database.session import create_postgres_engine, create_session_factory, dispose_engine
from app.main import create_app

TEST_PASSPHRASE = "aurora telescope obsidian cedar-horizon 2026!"


@pytest.mark.anyio
async def test_restart_persistence_with_fresh_engine_app_and_existing_session(
    clean_test_db: None,
    test_settings: DatabaseSettings,
) -> None:
    sec = AppSecuritySettings(environment="test")

    # Boot App Instance #1 with dedicated engine #1
    engine_1 = create_postgres_engine(test_settings, use_app_role=True, use_test_db=True)
    sf_1 = create_session_factory(engine_1)
    initialize_owner(
        sf_1,
        username="owner",
        display_name="Restart Owner",
        password=TEST_PASSPHRASE,
        confirm_password=TEST_PASSPHRASE,
        password_service=Argon2PasswordService(),
        settings=sec,
    )

    app_1 = create_app(db_settings=test_settings, security_settings=sec, engine=engine_1)
    saved_cookies: dict[str, str] = {}
    csrf_token = ""
    created_ids: dict[str, str] = {}

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_1), base_url="http://127.0.0.1") as c1:
            csrf_pre = (await c1.get("/api/v1/auth/csrf")).json()["csrf_token"]
            unlock = await c1.post(
                "/api/v1/auth/unlock",
                json={"password": TEST_PASSPHRASE},
                headers={"X-CSRF-Token": csrf_pre},
            )
            assert unlock.status_code == 200
            csrf_token = unlock.json()["csrf_token"]
            saved_cookies = dict(c1.cookies)
            hdrs = {"X-CSRF-Token": csrf_token}

            col = (await c1.post("/api/v1/collections", json={"name": "Persistent Vault"}, headers=hdrs)).json()
            res = (
                await c1.post(
                    "/api/v1/resources",
                    json={"url": "https://docs.python.org/3/library/asyncio.html", "collectionId": col["id"]},
                    headers=hdrs,
                )
            ).json()
            note = (
                await c1.post(
                    "/api/v1/notes",
                    json={"title": "Crash Recovery Note", "contentHtml": "<p>PostgreSQL WAL durability</p>"},
                    headers=hdrs,
                )
            ).json()
            task = (
                await c1.post(
                    "/api/v1/tasks",
                    json={"title": "Verify cold reboot", "status": "in_progress"},
                    headers=hdrs,
                )
            ).json()
            await c1.put("/api/v1/scratchpad", json={"content": "Survives process restart"}, headers=hdrs)

            created_ids = {"col": col["id"], "res": res["id"], "note": note["id"], "task": task["id"]}
    finally:
        dispose_engine(engine_1)

    # Boot brand-new App Instance #2 with fresh SQLAlchemy Engine #2 (simulating full backend restart)
    engine_2 = create_postgres_engine(test_settings, use_app_role=True, use_test_db=True)
    app_2 = create_app(db_settings=test_settings, security_settings=sec, engine=engine_2)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_2),
            base_url="http://127.0.0.1",
            cookies=saved_cookies,
        ) as c2:
            # Existing session cookie & CSRF token stored in PostgreSQL work seamlessly after backend restart
            me = await c2.get("/api/v1/auth/me")
            assert me.status_code == 200

            assert (await c2.get(f"/api/v1/collections/{created_ids['col']}")).json()["name"] == "Persistent Vault"
            assert (await c2.get(f"/api/v1/resources/{created_ids['res']}")).status_code == 200
            assert (await c2.get(f"/api/v1/notes/{created_ids['note']}")).json()["title"] == "Crash Recovery Note"
            assert (await c2.get(f"/api/v1/tasks/{created_ids['task']}")).json()["status"] == "in_progress"
            assert (await c2.get("/api/v1/scratchpad")).json()["content"] == "Survives process restart"

            search_hit = (await c2.get("/api/v1/search?q=durability")).json()
            assert any(item["entityId"] == created_ids["note"] for item in search_hit["items"])
    finally:
        dispose_engine(engine_2)


@pytest.mark.anyio
async def test_api_representative_latency_benchmark(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    sec = AppSecuritySettings(environment="test")
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    sf = create_session_factory(app_engine)
    initialize_owner(
        sf,
        username="owner",
        display_name="Perf Owner",
        password=TEST_PASSPHRASE,
        confirm_password=TEST_PASSPHRASE,
        password_service=Argon2PasswordService(),
        settings=sec,
    )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        csrf_pre = (await client.get("/api/v1/auth/csrf")).json()["csrf_token"]
        csrf = (
            await client.post(
                "/api/v1/auth/unlock",
                json={"password": TEST_PASSPHRASE},
                headers={"X-CSRF-Token": csrf_pre},
            )
        ).json()["csrf_token"]
        hdrs = {"X-CSRF-Token": csrf}

        # Seed realistic personal workspace dataset (50 resources, 30 notes, 50 tasks, 10 projects)
        url_lines = "\n".join(f"https://example.com/research/paper-{i}" for i in range(50))
        await client.post(
            "/api/v1/imports/resources",
            json={"mode": "urls", "rawText": url_lines},
            headers=hdrs,
        )
        md_files = [
            {"filename": f"note-{i}.md", "markdownText": f"# Note {i}\nDistributed PostgreSQL architecture summary {i}"}
            for i in range(30)
        ]
        await client.post("/api/v1/imports/notes", json={"files": md_files}, headers=hdrs)

        for i in range(10):
            p = (await client.post("/api/v1/projects", json={"name": f"Proj {i}", "status": "active"}, headers=hdrs)).json()
            for j in range(5):
                await client.post(
                    "/api/v1/tasks",
                    json={"title": f"Task {i}-{j}", "projectId": p["id"], "status": "done" if j % 2 == 0 else "todo"},
                    headers=hdrs,
                )

        endpoints = [
            ("GET /dashboard/summary", "/api/v1/dashboard/summary"),
            ("GET /resources?limit=50", "/api/v1/resources?limit=50"),
            ("GET /tasks?limit=50", "/api/v1/tasks?limit=50"),
            ("GET /search?q=PostgreSQL", "/api/v1/search?q=PostgreSQL"),
            ("GET /analytics/overview", "/api/v1/analytics/overview?window=weekly"),
            ("GET /workspace/snapshot?maxPerCollection=50", "/api/v1/workspace/snapshot?maxPerCollection=50"),
        ]

        print("\n[BENCHMARK] Dataset: 50 resources, 30 notes, 50 tasks, 10 projects (7 samples each)")
        for label, url in endpoints:
            samples_ms: list[float] = []
            for _ in range(7):
                t0 = time.perf_counter()
                r = await client.get(url)
                dt_ms = (time.perf_counter() - t0) * 1000.0
                assert r.status_code == 200
                samples_ms.append(dt_ms)
            med = statistics.median(samples_ms)
            p95 = max(samples_ms)
            print(f"  {label}: median={med:.2f}ms max={p95:.2f}ms (all={[round(x, 1) for x in samples_ms]})")
            assert med < 1500.0, f"{label} median latency too slow: {med:.2f}ms"
