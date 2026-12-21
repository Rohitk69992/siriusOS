from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import math
from pathlib import Path
import statistics
import subprocess
import time

import httpx
import pytest
from sqlalchemy import Engine, text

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
            sp_ver = (await c1.get("/api/v1/scratchpad")).json()["version"]
            await c1.put(
                "/api/v1/scratchpad",
                json={"content": "Survives process restart"},
                headers={**hdrs, "If-Match": f'"{sp_ver}"'},
            )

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


def _run_manage_pg(action: str) -> subprocess.CompletedProcess[str]:
    repo_root = Path(__file__).resolve().parents[2]
    manage_script = repo_root / "infrastructure" / "manage_local_pg.ps1"
    return subprocess.run(
        [
            "powershell",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(manage_script),
            "-Action",
            action,
            "-Mode",
            "test",
        ],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.anyio
async def test_persistence_across_real_postgres_stop_and_start(
    clean_test_db: None,
    migrator_engine: Engine,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    sec = AppSecuritySettings(environment="test")
    engine_1 = create_postgres_engine(test_settings, use_app_role=True, use_test_db=True)
    sf_1 = create_session_factory(engine_1)
    initialize_owner(
        sf_1,
        username="owner",
        display_name="PG Restart Owner",
        password=TEST_PASSPHRASE,
        confirm_password=TEST_PASSPHRASE,
        password_service=Argon2PasswordService(sec),
        settings=sec,
    )
    app_1 = create_app(db_settings=test_settings, security_settings=sec, engine=engine_1)
    saved_cookies: dict[str, str] = {}
    ids: dict[str, str] = {}

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_1), base_url="http://127.0.0.1"
        ) as c1:
            csrf_pre = (await c1.get("/api/v1/auth/csrf")).json()["csrf_token"]
            unlock = await c1.post(
                "/api/v1/auth/unlock",
                json={"password": TEST_PASSPHRASE},
                headers={"X-CSRF-Token": csrf_pre},
            )
            assert unlock.status_code == 200
            csrf = unlock.json()["csrf_token"]
            saved_cookies = dict(c1.cookies)
            hdrs = {"X-CSRF-Token": csrf}

            col = (await c1.post("/api/v1/collections", json={"name": "Cold Restart Col"}, headers=hdrs)).json()
            res = (
                await c1.post(
                    "/api/v1/resources",
                    json={"url": "https://www.postgresql.org/docs/current/wal.html", "collectionId": col["id"]},
                    headers=hdrs,
                )
            ).json()
            note = (
                await c1.post(
                    "/api/v1/notes",
                    json={
                        "title": "PostgreSQL WAL Restart Check",
                        "contentHtml": "<details open><summary>WAL</summary><p>fsync durability check</p></details>",
                    },
                    headers=hdrs,
                )
            ).json()
            track = (
                await c1.post(
                    "/api/v1/learning/tracks",
                    json={
                        "name": "DB Internals",
                        "modules": [{"title": "WAL", "topics": [{"title": "Checkpoint"}]}],
                    },
                    headers=hdrs,
                )
            ).json()
            topic_id = track["modules"][0]["topics"][0]["id"]
            rev = await c1.post(
                f"/api/v1/revisions/{topic_id}/attempts",
                json={"confidence": 4, "notes": "Verified before PG stop"},
                headers={**hdrs, "If-Match": str(track["modules"][0]["topics"][0]["version"])},
            )
            assert rev.status_code == 201
            cdb = (
                await c1.post(
                    "/api/v1/databases",
                    json={
                        "name": "Durability Matrix",
                        "properties": [{"id": "c-name", "name": "Name", "type": "text"}],
                        "records": [{"values": {"c-name": "pg_ctl restart survived"}}],
                    },
                    headers=hdrs,
                )
            ).json()
            ids = {
                "col": col["id"],
                "res": res["id"],
                "note": note["id"],
                "topic": topic_id,
                "db": cdb["id"],
            }
    finally:
        dispose_engine(engine_1)

    # Close all idle pooled test connections before shutting down the isolated test cluster
    app_engine.dispose()
    migrator_engine.dispose()

    stop_proc = _run_manage_pg("stop")
    assert stop_proc.returncode == 0, f"PG stop failed: {stop_proc.stdout}\n{stop_proc.stderr}"

    # Verify PostgreSQL is genuinely stopped
    probe_down_engine = create_postgres_engine(test_settings, use_app_role=True, use_test_db=True)
    try:
        with pytest.raises(Exception):
            with probe_down_engine.connect() as conn:
                conn.execute(text("SELECT 1"))
    finally:
        dispose_engine(probe_down_engine)

    start_proc = _run_manage_pg("start")
    assert start_proc.returncode == 0, f"PG start failed: {start_proc.stdout}\n{start_proc.stderr}"

    # Boot fresh engine + app after real PostgreSQL stop/start
    engine_2 = create_postgres_engine(test_settings, use_app_role=True, use_test_db=True)
    app_2 = create_app(db_settings=test_settings, security_settings=sec, engine=engine_2)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_2),
            base_url="http://127.0.0.1",
            cookies=saved_cookies,
        ) as c2:
            assert (await c2.get("/api/v1/auth/me")).status_code == 200
            assert (await c2.get(f"/api/v1/collections/{ids['col']}")).json()["name"] == "Cold Restart Col"
            assert (await c2.get(f"/api/v1/resources/{ids['res']}")).status_code == 200
            fetched_note = (await c2.get(f"/api/v1/notes/{ids['note']}")).json()
            assert "<details open>" in fetched_note["contentHtml"]
            assert len((await c2.get(f"/api/v1/learning/topics/{ids['topic']}")).json()["revisionHistory"]) == 1
            recs = (await c2.get(f"/api/v1/databases/{ids['db']}/records")).json()["items"]
            assert recs[0]["values"]["c-name"] == "pg_ctl restart survived"
            hits = (await c2.get("/api/v1/search?q=fsync")).json()["items"]
            assert any(h["entityId"] == ids["note"] for h in hits)
    finally:
        dispose_engine(engine_2)


def _pct95(samples: list[float]) -> float:
    ordered = sorted(samples)
    idx = max(0, min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1))
    return ordered[idx]


@pytest.mark.anyio
async def test_api_multi_dataset_latency_and_concurrency_benchmark(
    clean_test_db: None,
    migrator_engine: Engine,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    from tests.conftest import truncate_all_domain_tables

    sec = AppSecuritySettings(environment="test")

    for dataset_label, n_res, n_notes, n_proj, n_tasks_per_proj, n_db_rows in (
        ("Dataset-Small (50r/30n/50t/30db)", 50, 30, 10, 5, 30),
        ("Dataset-Medium (250r/100n/250t/200db)", 250, 100, 25, 10, 200),
    ):
        truncate_all_domain_tables(migrator_engine)
        sf = create_session_factory(app_engine)
        initialize_owner(
            sf,
            username="owner",
            display_name="Benchmark Owner",
            password=TEST_PASSPHRASE,
            confirm_password=TEST_PASSPHRASE,
            password_service=Argon2PasswordService(sec),
            settings=sec,
        )
        app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as client:
            csrf_pre = (await client.get("/api/v1/auth/csrf")).json()["csrf_token"]
            csrf = (
                await client.post(
                    "/api/v1/auth/unlock",
                    json={"password": TEST_PASSPHRASE},
                    headers={"X-CSRF-Token": csrf_pre},
                )
            ).json()["csrf_token"]
            hdrs = {"X-CSRF-Token": csrf}

            url_lines = "\n".join(f"https://example.com/bench/{dataset_label[:5]}/{i}" for i in range(n_res))
            await client.post(
                "/api/v1/imports/resources",
                json={"mode": "urls", "rawText": url_lines},
                headers=hdrs,
            )
            md_files = [
                {
                    "filename": f"bench-note-{i}.md",
                    "markdownText": f"# Bench Note {i}\nPostgreSQL indexed search benchmark document {i}",
                }
                for i in range(n_notes)
            ]
            await client.post("/api/v1/imports/notes", json={"files": md_files}, headers=hdrs)

            for i in range(n_proj):
                p = (await client.post("/api/v1/projects", json={"name": f"Proj {i}", "status": "active"}, headers=hdrs)).json()
                for j in range(n_tasks_per_proj):
                    await client.post(
                        "/api/v1/tasks",
                        json={"title": f"Task {i}-{j}", "projectId": p["id"], "status": "done" if j % 2 == 0 else "todo"},
                        headers=hdrs,
                    )

            cdb = (
                await client.post(
                    "/api/v1/databases",
                    json={
                        "name": f"Bench DB {dataset_label}",
                        "properties": [
                            {"id": "c-title", "name": "Title", "type": "text"},
                            {"id": "c-score", "name": "Score", "type": "number"},
                        ],
                        "records": [
                            {"values": {"c-title": f"Item {i}", "c-score": i}, "sortOrder": i}
                            for i in range(n_db_rows)
                        ],
                    },
                    headers=hdrs,
                )
            ).json()

            target_note = (await client.get("/api/v1/notes?limit=1")).json()["items"][0]

            get_targets = [
                ("GET /auth/me", "/api/v1/auth/me"),
                ("GET /dashboard/summary", "/api/v1/dashboard/summary"),
                ("GET /resources?limit=50", "/api/v1/resources?limit=50"),
                ("GET /tasks?limit=50", "/api/v1/tasks?limit=50"),
                ("GET /search?q=PostgreSQL", "/api/v1/search?q=PostgreSQL"),
                (f"GET /databases/{{id}}/records?limit=50", f"/api/v1/databases/{cdb['id']}/records?limit=50"),
                ("GET /analytics/overview", "/api/v1/analytics/overview?window=weekly"),
                ("GET /workspace/snapshot?maxPerCollection=50", "/api/v1/workspace/snapshot?maxPerCollection=50"),
            ]

            print(
                f"\n[BENCHMARK-MULTIDATASET] {dataset_label} | in-process ASGI over localhost PG (1 warmup + 9 samples):"
            )
            for label, url in get_targets:
                warm = await client.get(url)
                assert warm.status_code == 200
                samples: list[float] = []
                for _ in range(9):
                    t0 = time.perf_counter()
                    r = await client.get(url)
                    dt = (time.perf_counter() - t0) * 1000.0
                    assert r.status_code == 200
                    samples.append(dt)
                print(
                    f"  {label}: min={min(samples):.2f}ms median={statistics.median(samples):.2f}ms "
                    f"p95={_pct95(samples):.2f}ms max={max(samples):.2f}ms errors=0"
                )
                assert _pct95(samples) < 1500.0

            # Measure authenticated writes (POST /resources + PATCH /notes/{id})
            post_samples: list[float] = []
            for k in range(5):
                t0 = time.perf_counter()
                r_w = await client.post(
                    "/api/v1/resources",
                    json={"url": f"https://example.com/write-bench/{k}"},
                    headers=hdrs,
                )
                dt = (time.perf_counter() - t0) * 1000.0
                assert r_w.status_code == 201
                post_samples.append(dt)
            print(
                f"  POST /resources: min={min(post_samples):.2f}ms median={statistics.median(post_samples):.2f}ms "
                f"p95={_pct95(post_samples):.2f}ms max={max(post_samples):.2f}ms errors=0"
            )

            patch_samples: list[float] = []
            cur_ver = target_note["version"]
            for k in range(5):
                t0 = time.perf_counter()
                r_p = await client.patch(
                    f"/api/v1/notes/{target_note['id']}",
                    json={"title": f"Updated Bench {k}"},
                    headers={**hdrs, "If-Match": f'"{cur_ver}"'},
                )
                dt = (time.perf_counter() - t0) * 1000.0
                assert r_p.status_code == 200
                cur_ver = r_p.json()["version"]
                patch_samples.append(dt)
            print(
                f"  PATCH /notes/{{id}}: min={min(patch_samples):.2f}ms median={statistics.median(patch_samples):.2f}ms "
                f"p95={_pct95(patch_samples):.2f}ms max={max(patch_samples):.2f}ms errors=0"
            )

            # 10-way concurrent authenticated read burst
            t0 = time.perf_counter()
            burst = await asyncio.gather(
                *(client.get("/api/v1/dashboard/summary") for _ in range(10))
            )
            burst_ms = (time.perf_counter() - t0) * 1000.0
            assert all(resp.status_code == 200 for resp in burst)
            print(f"  10x Concurrent GET /dashboard/summary: wall={burst_ms:.2f}ms errors=0")
