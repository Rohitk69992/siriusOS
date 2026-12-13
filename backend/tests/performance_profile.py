"""Opt-in, synthetic ASGI profiling. Requires exclusive access to the test cluster."""
import asyncio
from datetime import datetime, timedelta, timezone
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import platform
import secrets
import shutil
import statistics
import subprocess
import tempfile
import time
from uuid import UUID

import httpx
import pytest
from sqlalchemy import event, select, text

from app.auth.password import Argon2PasswordService
from app.auth.service import initialize_owner
from app.core.config import AppSecuritySettings
from app.database.base import Base
from app.domains.migration_source import persist_new_workspace
from app.main import create_app
from tests.test_migration_source import mixed_source


def uid(group, i):
    return UUID(int=(group << 96) + i + 1)


def seed(conn, n):
    base = mixed_source()
    persist_new_workspace(conn, base)
    tables = Base.metadata.tables
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)

    def insert(name, count, make):
        for lo in range(0, count, 500):
            conn.execute(tables[name].insert(), [make(i) for i in range(lo, min(count, lo + 500))])

    def life(i):
        return dict(updated_at=start - timedelta(hours=i % 1000),
                    archived_at=start if i % 19 == 0 else None,
                    deleted_at=start if i % 41 == 0 else None)

    def title(i):
        return ("quasar" if i % 101 == 0 else "PostgreSQL") + f" query planning {i}"

    counts = [n, n * 2, n, n // 10, n // 10, n]
    kinds = ["note", "resource", "task", "project", "collection", "learning_topic"]
    for group, (kind, count) in enumerate(zip(kinds, counts), 1):
        insert("workspace_entities", count, lambda i: dict(id=uid(group, i), entity_type=kind))
    insert("tags", n // 5, lambda i: dict(id=uid(7, i), name=f"topic-{i}"))
    insert("collections", n // 10, lambda i: dict(id=uid(5, i), name=f"Folder {i}",
                                                  parent_id=uid(5, (i-1)//5) if i else None))
    insert("projects", n // 10, lambda i: dict(id=uid(4, i), name=title(i), category="software"))
    insert("tasks", n, lambda i: dict(id=uid(3, i), title=title(i), status="done" if i % 3 else "todo",
                                      project_id=uid(4, i//10), due_date=start.date()+timedelta(days=i), **life(i)))
    insert("notes", n, lambda i: dict(id=uid(1, i), title=title(i), plain_text=title(i),
                                      content_html=f"<p>{title(i)} $x^{i}$</p>", **life(i)))
    insert("note_revisions", n*4, lambda i: dict(note_id=uid(1, i % n), title=title(i),
           content_html=f"<p>{i}</p>", revision_timestamp=start-timedelta(hours=i)))
    insert("resources", 2*n, lambda i: dict(id=uid(2, i), title=title(i), content_type="article",
           url=f"https://example.org/{i}", normalized_url=f"https://example.org/{i}", source_platform="web",
           collection_id=uid(5, i//20), **life(i)))
    insert("resource_tags", 2*n, lambda i: dict(resource_id=uid(2, i), tag_id=uid(7, 0 if i%3 else i//10)))
    insert("entity_relations", 6*n, lambda i: dict(source_type="resource", source_id=uid(2, i//3),
           target_type="note", target_id=uid(1, (i//3+i%3) % n), relation_kind="linked_note"))
    insert("activity_records", 10*n, lambda i: dict(entity_type="note", entity_id=str(uid(1, i%n)),
           entity_title=title(i), action="Read", occurred_at=start-timedelta(minutes=i)))
    module = conn.execute(select(tables["learning_modules"])).first()
    insert("learning_topics", n, lambda i: dict(id=uid(6, i), title=title(i), track_id=module.track_id,
           module_id=module.id, competency_level=i%6, next_revision_date=start.date()+timedelta(days=i)))
    prop = conn.execute(select(tables["custom_database_properties"])).first()
    insert("custom_database_records", 2*n, lambda i: dict(id=uid(8, i), database_id=prop.database_id, sort_order=i+1))
    insert("custom_database_record_values", 2*n, lambda i: dict(record_id=uid(8, i), database_id=prop.database_id,
           property_id=prop.id, value_boolean=bool(i%3)))
    return prop.database_id


def summary(samples):
    ordered = sorted(samples)
    result = dict(n=len(samples), median=round(statistics.median(samples), 2), maximum=round(max(samples), 2))
    for p, minimum in [(95, 30), (99, 100)]:
        if len(samples) >= minimum:
            result[f"p{p}"] = round(ordered[math.ceil(len(samples)*p/100)-1], 2)
    return result


def resources():
    """Counters for this process only. I/O includes cached and non-disk reads."""
    if os.name != "nt":
        import resource
        return {"maxRssPlatformUnits": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.windll.kernel32
    counters = (ctypes.c_ulonglong * 6)()
    handle = wintypes.HANDLE(-1)
    if not kernel.GetProcessIoCounters(handle, ctypes.byref(counters)):
        raise ctypes.WinError()
    memory = (ctypes.c_size_t * 12)()
    memory[0] = ctypes.sizeof(memory)
    if not ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(memory), ctypes.sizeof(memory)):
        raise ctypes.WinError()
    return dict(readBytes=counters[3], writeBytes=counters[4], peakRss=memory[1], rss=memory[2])


def inventory(conn):
    rows = conn.execute(text("""
        SELECT s.relname, s.indexrelname, am.amname, pg_get_indexdef(x.indexrelid),
               x.indisprimary, x.indisunique, x.indisvalid, pg_relation_size(x.indexrelid), s.idx_scan,
               EXISTS (SELECT 1 FROM pg_constraint c WHERE c.conindid=x.indexrelid),
               t.n_tup_ins, t.n_tup_upd, t.n_tup_del
        FROM pg_stat_user_indexes s JOIN pg_index x USING(indexrelid)
        JOIN pg_class i ON i.oid=x.indexrelid JOIN pg_am am ON am.oid=i.relam
        JOIN pg_stat_user_tables t ON t.relid=s.relid
        WHERE s.schemaname='public' ORDER BY s.relname,s.indexrelname
    """))
    report = [tuple(r) for r in rows]
    missing = conn.execute(text("""
        SELECT c.conrelid::regclass::text, c.conname FROM pg_constraint c
        WHERE c.contype='f' AND c.connamespace='public'::regnamespace
        AND NOT EXISTS (SELECT 1 FROM pg_index i WHERE i.indrelid=c.conrelid AND i.indisvalid
            AND i.indpred IS NULL AND i.indkey[0:cardinality(c.conkey)-1] @> c.conkey)
        ORDER BY 1,2
    """))
    return dict(indexes=report, foreignKeysWithoutLeadingIndex=[tuple(r) for r in missing])


@pytest.mark.anyio
async def test_profile(clean_test_db, app_engine, app_session_factory, test_settings, migrator_engine, tmp_path):
    n = int(os.getenv("PERF_SIZE", "250"))
    repeat = int(os.getenv("PERF_REPEAT", "30"))
    workers = int(os.getenv("PERF_WORKERS", "4"))
    assert 50 <= n <= 5000 and n % 10 == 0 and 3 <= repeat <= 100 and 1 <= workers <= 8
    assert shutil.disk_usage(tmp_path).free > 2**30
    begin = time.perf_counter()
    assert not Path(tempfile.gettempdir()).resolve().is_relative_to(Path(__file__).resolve().parents[2])
    with app_engine.begin() as conn:
        assert tuple(conn.execute(text("SELECT current_database(), current_user, inet_server_port()")).one()) == (
            "siriusos_test", "siriusos_app", 5436)
        dbid = seed(conn, n)
    with migrator_engine.begin() as conn:
        conn.exec_driver_sql("ANALYZE")
        indexes = conn.execute(text("""
            SELECT i.relname, pg_get_indexdef(i.oid), pg_relation_size(i.oid), x.indisvalid,
                   s.idx_scan, x.indisunique FROM pg_index x JOIN pg_class i ON i.oid=x.indexrelid
            JOIN pg_stat_user_indexes s ON s.indexrelid=i.oid WHERE s.schemaname='public'
            ORDER BY i.relname""")).all()
        settings = dict(conn.execute(text("""SELECT name, setting FROM pg_settings WHERE name IN
            ('server_version','shared_buffers','work_mem','max_connections')""")).all())
    print("PROFILE seeded", n, round(time.perf_counter()-begin, 2), len(indexes), flush=True)
    cfg = AppSecuritySettings(environment="test", storage_root=tmp_path / "perf")
    password = secrets.token_urlsafe(32)
    initialize_owner(app_session_factory, username="owner", display_name="Synthetic", password=password,
                     confirm_password=password, password_service=Argon2PasswordService(cfg), settings=cfg)
    app = create_app(db_settings=test_settings, security_settings=cfg, engine=app_engine)
    from app.domains.storage import Storage
    app.state.storage = Storage(cfg)
    report = dict(size=n, repeat=repeat, workers=workers, indexes=[tuple(row) for row in indexes],
                  settings=settings, python=platform.python_version(), os=platform.system(), routes={}, plans={},
                  commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip())
    report["packages"] = {p: version(p) for p in ("fastapi","sqlalchemy","psycopg","httpx","pydantic")}
    report["process"] = resources()
    report["pool"] = [test_settings.db_pool_size, test_settings.db_max_overflow, test_settings.db_pool_timeout]
    queries, times, occupancy = [], [], []

    def before(conn, cursor, statement, parameters, context, many):
        context.started_at = time.perf_counter()

    def after(conn, cursor, statement, parameters, context, many):
        times.append((time.perf_counter()-context.started_at)*1000)
        if statement.startswith("SELECT") and "owner" not in statement and len(queries) < 64:
            queries.append((statement, parameters))
        occupancy.append(app_engine.pool.checkedout())

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1/api/v1/") as client:
        pre = (await client.get("auth/csrf")).json()["csrf_token"]
        start = time.perf_counter()
        auth = await client.post("auth/unlock", json={"password": password}, headers={"X-CSRF-Token": pre})
        report["unlockMs"] = round((time.perf_counter()-start)*1000, 2)
        csrf = {"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": auth.raise_for_status().json()["csrf_token"]}
        data = b"a" * (8*1024**2)
        upload = await client.post("attachments/upload", files={"file": ("synthetic.txt", data, "text/plain")}, headers=csrf)
        assert upload.is_success, upload.status_code
        content = "attachments/" + upload.raise_for_status().json()["id"] + "/content"
        paths = dict(session="auth/me", dashboard="dashboard/summary", resources="resources?limit=50",
            tagged=f"resources?tagId={uid(7,0)}", collections="collections", notes="notes?limit=50",
            note=f"notes/{uid(1,1)}", search="search?q=PostgreSQL", rare="search?q=quasar",
            graph="graph?limit=50", focus=f"graph?focusEntityType=note&focusEntityId={uid(1,1)}",
            backlinks=f"graph/backlinks/note/{uid(1,1)}", tasks="tasks?limit=50", projects="projects",
            learning="learning/tracks", revisions="revisions/queue", records=f"databases/{dbid}/records?limit=50",
            filtered=f"databases/{dbid}/records?search=true", calendar="calendar/events", activity="activity",
            analytics="analytics/overview?window=weekly", files="attachments", download=content, partial=content)
        event.listen(app_engine, "before_cursor_execute", before)
        event.listen(app_engine, "after_cursor_execute", after)
        try:
            for name, path in paths.items():
                assert time.perf_counter()-begin < 900
                headers = {"Range": "bytes=0-4095"} if name == "partial" else {}
                timings, sql, counts = [], [], []
                start_io = resources()
                assert start_io.get("rss", 0) < 1500 * 1024**2
                cpu = time.process_time()
                for _ in range(repeat+1):
                    queries.clear()
                    times.clear()
                    start = time.perf_counter()
                    res = await client.get(path, headers=headers)
                    timings.append((time.perf_counter()-start)*1000)
                    assert res.status_code == (206 if headers else 200), name
                    if name in ("partial", "download"):
                        assert res.content == (data[:4096] if headers else data)
                    sql.append(sum(times))
                    counts.append(len(times))
                stats = dict(summary(timings[1:]), first=round(timings[0],2), sqlMs=round(statistics.median(sql[1:]),2),
                             queries=max(counts), bytes=len(res.content), cpuSeconds=round(time.process_time()-cpu,3))
                end_io = resources()
                stats["process"] = end_io
                stats["readDelta"] = end_io.get("readBytes", 0) - start_io.get("readBytes", 0)
                report["routes"][name] = stats
                print("PROFILE", name, stats["median"], stats["maximum"], stats["queries"], stats["sqlMs"], flush=True)
                plans = []
                with app_engine.connect() as conn:
                    conn.exec_driver_sql("SET TRANSACTION READ ONLY")
                    for statement, params in list(queries):
                        plan = conn.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statement, params).scalar()[0]
                        def project(node):
                            fields = ("Node Type","Relation Name","Index Name","Plan Rows","Actual Rows","Actual Loops",
                                      "Shared Hit Blocks","Shared Read Blocks","Rows Removed by Filter","Sort Method")
                            return {**{k: node[k] for k in fields if k in node},
                                    "children": [project(child) for child in node.get("Plans", [])]}
                        plans.append(dict(ms=plan["Execution Time"], plan=project(plan["Plan"])))
                report["plans"][name] = plans
            async def request(i):
                start = time.perf_counter()
                if i % 5 == 0:
                    response = await client.post("tasks", json={"title": f"Concurrent {i}"}, headers=csrf)
                    assert response.status_code == 201
                else:
                    response = await client.get(paths[("notes","records","session","partial")[i%4]],
                                                headers={"Range": "bytes=0-4095"})
                    assert response.is_success
                return (time.perf_counter()-start)*1000
            samples = []
            start = time.perf_counter()
            for i in range(0, 40, workers):
                samples.extend(await asyncio.gather(*(request(j) for j in range(i, min(i+workers,40)))))
            report["mixed"] = dict(summary(samples), peakConnections=max(occupancy),
                                   rps=round(len(samples)/(time.perf_counter()-start),2))
            print("PROFILE mixed", report["mixed"])
            if os.getenv("PERF_SWEEP") == "1":
                report["sweep"] = {}
                async def varied(i):
                    if i % 5 == 0:
                        return await request(i+100)
                    name = ("partial", "dashboard", "rare", "focus", "records", "session")[i%6]
                    started = time.perf_counter()
                    response = await client.get(paths[name], headers={"Range":"bytes=0-4095"} if name=="partial" else {})
                    assert response.is_success
                    return (time.perf_counter()-started)*1000

                for width in (1, 5, 10, 20):
                    samples = []
                    occupancy.clear()
                    cpu = time.process_time()
                    start = time.perf_counter()
                    for i in range(0, 40, width):
                        assert time.perf_counter()-begin < 900
                        samples.extend(await asyncio.gather(*(varied(j) for j in range(i, i+width))))
                    metrics = dict(summary(samples), peak=max(occupancy), idle=app_engine.pool.checkedout(),
                                   rps=round(40/(time.perf_counter()-start),2),
                                   cpuSeconds=round(time.process_time()-cpu,3), process=resources())
                    report["sweep"][width] = metrics
                    print("PROFILE width", width, metrics, flush=True)
                    assert metrics["idle"] == 0
        finally:
            event.remove(app_engine, "before_cursor_execute", before)
            event.remove(app_engine, "after_cursor_execute", after)
    with app_engine.connect() as conn:
        report["catalog"] = inventory(conn)
        report["db"] = dict(conn.execute(text("""
            SELECT deadlocks, temp_bytes, blks_read, blks_hit FROM pg_stat_database
            WHERE datname=current_database()""")).mappings().one())
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", prefix="sirius-perf-", delete=False) as f:
        json.dump(report, f)
        print("PROFILE report", Path(f.name).name)

def test_migration_cost(clean_test_db, app_engine):
    """Measure structured conversion independently of the browser/file benchmark."""
    from app.domains.migration_reconcile import differences
    from tests.test_migration_source import source_fixture
    import tracemalloc

    n = int(os.getenv("PERF_SIZE", "250"))
    assert 50 <= n <= 5000
    docs = source_fixture()
    docs["workspace.json"]["notes"] = [
        dict(id=str(uid(1,i)), title=f"Technical note {i}", contentHtml=f"<p>Math $x^{i}$</p>",
             plainText=f"Math $x^{i}$", createdAt="2023-05-15T00:00:00Z", updatedAt="2024-05-15T00:00:00Z")
        for i in range(n)
    ]
    count = 0

    def count_calls(*args):
        nonlocal count
        count += 1

    with app_engine.begin() as conn:
        event.listen(conn, "before_cursor_execute", count_calls)
        tracemalloc.start()
        try:
            start = time.perf_counter()
            persist_new_workspace(conn, docs)
            written = time.perf_counter()
            calls = count
            assert not differences(conn, docs, None)
            print("PROFILE migration", n, calls, round(written-start, 3), round(time.perf_counter()-written, 3),
                  tracemalloc.get_traced_memory()[1], flush=True)
        finally:
            tracemalloc.stop()
            event.remove(conn, "before_cursor_execute", count_calls)
