from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import uuid

import httpx
import pytest
from sqlalchemy import Engine, func, select

from app.auth.password import Argon2PasswordService
from app.auth.service import initialize_owner
from app.core.config import AppSecuritySettings, DatabaseSettings
from app.database.session import create_session_factory
from app.main import create_app
from app.models.library import Attachment, FileObject
from app.models.workspace import WorkspaceEntity

TEST_PASSPHRASE = "aurora telescope obsidian cedar-horizon 2026!"


async def _unlock_owner(app_engine: Engine, client: httpx.AsyncClient) -> str:
    sf = create_session_factory(app_engine)
    hasher = Argon2PasswordService()
    initialize_owner(
        sf,
        username="owner",
        display_name="Owner",
        password=TEST_PASSPHRASE,
        confirm_password=TEST_PASSPHRASE,
        password_service=hasher,
        settings=AppSecuritySettings(environment="test"),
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
async def test_empty_workspace_behavior(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    app = create_app(db_settings=test_settings, security_settings=AppSecuritySettings(environment="test"), engine=app_engine)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        await _unlock_owner(app_engine, client)

        dash = (await client.get("/api/v1/dashboard/summary")).json()
        counts = dash["counts"]
        assert all(v == 0 for v in counts.values())
        assert dash["priorities"] == []
        assert dash["continueReading"] == []
        assert dash["recentActivities"] == []

        analytics = (await client.get("/api/v1/analytics/overview?window=weekly")).json()
        assert analytics["hasAnyData"] is False
        assert analytics["completedTasks"] == 0

        skills = (await client.get("/api/v1/skills/summary")).json()
        assert skills["totalTracks"] == 0 and skills["tracks"] == []

        rev_q = (await client.get("/api/v1/revisions/queue")).json()
        assert rev_q["totalCount"] == 0 and rev_q["items"] == []

        assert (await client.get("/api/v1/favorites")).json() == []
        assert (await client.get("/api/v1/trash")).json()["total"] == 0
        assert (await client.get("/api/v1/search?q=postgres")).json()["total"] == 0


@pytest.mark.anyio
async def test_workflow_g_and_h_preferences_pins_search_analytics_and_reviews(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    app = create_app(db_settings=test_settings, security_settings=AppSecuritySettings(environment="test"), engine=app_engine)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        csrf = await _unlock_owner(app_engine, client)
        hdrs = {"X-CSRF-Token": csrf}

        # Preferences ETag + invalid timezone validation
        prefs0 = await client.get("/api/v1/preferences")
        assert prefs0.status_code == 200
        assert prefs0.headers.get("etag") == '"1"'

        bad_tz = await client.patch(
            "/api/v1/preferences",
            json={"timezone": "Mars/OlympusMons"},
            headers={**hdrs, "If-Match": '"1"'},
        )
        assert bad_tz.status_code == 422

        prefs1 = await client.patch(
            "/api/v1/preferences",
            json={"ownerName": "Rohit", "timezone": "Asia/Kolkata", "revisionIntervalsDays": [1, 3, 7, 21]},
            headers={**hdrs, "If-Match": '"1"'},
        )
        assert prefs1.status_code == 200
        assert prefs1.json()["version"] == 2 and prefs1.json()["ownerName"] == "Rohit"

        # Scratchpad convert rollback safety on 409 conflict & success clear on Note conversion
        await client.post("/api/v1/resources", json={"url": "https://example.com/dup-scratch"}, headers=hdrs)
        sp_upd = await client.put(
            "/api/v1/scratchpad",
            json={"content": "Check https://example.com/dup-scratch soon"},
            headers={**hdrs, "If-Match": f'"{prefs1.json()["version"]}"'},
        )
        assert sp_upd.status_code == 200

        conv_fail = await client.post(
            "/api/v1/scratchpad/convert",
            json={"targetType": "resource", "clearScratchpad": True},
            headers=hdrs,
        )
        assert conv_fail.status_code == 409
        sp_still_there = (await client.get("/api/v1/scratchpad")).json()
        assert "dup-scratch" in sp_still_there["content"]

        conv_note = await client.post(
            "/api/v1/scratchpad/convert",
            json={"targetType": "note", "title": "PostgreSQL WAL Deep Dive", "clearScratchpad": True},
            headers={**hdrs, "Idempotency-Key": "sp-conv-1"},
        )
        assert conv_note.status_code == 201
        note_id = conv_note.json()["createdId"]
        assert (await client.get("/api/v1/scratchpad")).json()["content"] == ""

        # Pinning syncs .pinned flag & reorder
        pin_r = await client.post(
            "/api/v1/pinned-items",
            json={"entityType": "note", "entityId": note_id},
            headers=hdrs,
        )
        assert pin_r.status_code == 201
        assert (await client.get(f"/api/v1/notes/{note_id}")).json()["pinned"] is True

        # Saved custom views CRUD
        sv = await client.post(
            "/api/v1/saved-views",
            json={"module": "tasks", "name": "High Priority", "filters": {"priority": "high"}},
            headers=hdrs,
        )
        assert sv.status_code == 201
        sv_id = sv.json()["id"]
        assert len((await client.get("/api/v1/saved-views?module=tasks")).json()) == 1
        assert (await client.delete(f"/api/v1/saved-views/{sv_id}", headers=hdrs)).status_code == 200

        # Activity feed & entity existence guard
        fake_act = await client.post(
            "/api/v1/activity/events",
            json={"action": "Opened", "entityType": "note", "entityId": str(uuid.uuid4()), "entityTitle": "Ghost"},
            headers=hdrs,
        )
        assert fake_act.status_code == 422

        # Soft-deleted items MUST NOT appear in search; HTML snippets stripped cleanly
        del_note = (
            await client.post(
                "/api/v1/notes",
                json={"title": "Deleted Secret", "contentHtml": "<p>PostgreSQL hidden</p>"},
                headers=hdrs,
            )
        ).json()
        await client.delete(f"/api/v1/notes/{del_note['id']}", headers={**hdrs, "If-Match": str(del_note["version"])})

        search_res = (await client.get("/api/v1/search?q=PostgreSQL")).json()
        found_ids = {item["entityId"] for item in search_res["items"]}
        assert note_id in found_ids
        assert del_note["id"] not in found_ids
        for item in search_res["items"]:
            assert "<script" not in item["snippet"].lower()

        # Analytics & Weekly Review persistence
        analytics = (await client.get("/api/v1/analytics/overview?window=monthly")).json()
        assert analytics["hasAnyData"] is True and analytics["resourcesTotal"] == 1

        rev_put = await client.put(
            "/api/v1/reviews/weekly/2026-12-W",
            json={"observations": "Strong PostgreSQL API week", "nextPriorities": "Phase 2.4 storage"},
            headers=hdrs,
        )
        assert rev_put.status_code == 200
        assert rev_put.json()["reflection"]["observations"] == "Strong PostgreSQL API week"
        rev_get = await client.get("/api/v1/reviews/weekly/2026-12-W")
        assert rev_get.status_code == 200 and rev_get.json()["reflection"]["periodKey"] == "2026-12-W"


@pytest.mark.anyio
async def test_workflow_i_trash_restore_purge_imports_exports_snapshot_and_deferred(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    app = create_app(db_settings=test_settings, security_settings=AppSecuritySettings(environment="test"), engine=app_engine)
    sf = create_session_factory(app_engine)

    # Seed one soft-deleted Attachment to prove emptyTrash & perm delete protect Phase 2.4 binaries
    att_id = uuid.uuid4()
    fobj_id = uuid.uuid4()
    digest = hashlib.sha256(b"trashed-bin").hexdigest()
    with sf() as db:
        db.add(
            FileObject(
                id=fobj_id,
                storage_key=f"test/{att_id}.pdf",
                content_hash=digest,
                byte_size=1024,
                mime_type="application/pdf",
                upload_status="ready",
            )
        )
        db.flush()
        db.add(WorkspaceEntity(id=att_id, entity_type="attachment"))
        db.flush()
        db.add(
            Attachment(
                id=att_id,
                entity_type="attachment",
                file_object_id=fobj_id,
                name="Trashed PDF",
                original_name="trashed.pdf",
                mime_type="application/pdf",
                size_bytes=1024,
                file_kind="pdf",
                content_hash=digest,
                deleted_at=datetime.now(timezone.utc),
            )
        )
        db.commit()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        csrf = await _unlock_owner(app_engine, client)
        hdrs = {"X-CSRF-Token": csrf}

        # Resource restore URL conflict -> 409
        r_old = (await client.post("/api/v1/resources", json={"url": "https://example.com/conflict"}, headers=hdrs)).json()
        deleted_resource = (await client.delete(f"/api/v1/resources/{r_old['id']}", headers={**hdrs, "If-Match": str(r_old["version"])})).json()
        await client.post("/api/v1/resources", json={"url": "https://www.example.com/conflict/"}, headers=hdrs)
        restore_conflict = await client.post(f"/api/v1/trash/resource/{r_old['id']}/restore", headers={**hdrs, "If-Match": str(deleted_resource["version"])})
        assert restore_conflict.status_code == 409

        # Permanent delete requires Trash first (active -> 409), attachment purge deferred (409)
        active_note = (await client.post("/api/v1/notes", json={"title": "Active Note"}, headers=hdrs)).json()
        assert (await client.delete(f"/api/v1/trash/note/{active_note['id']}", headers=hdrs)).status_code == 409
        assert (await client.delete(f"/api/v1/trash/attachment/{att_id}", headers=hdrs)).status_code == 409

        # Permanent delete of trashed LearningTrack purges both track & child topics from workspace_entities (0 orphans!)
        track = (
            await client.post(
                "/api/v1/learning/tracks",
                json={"name": "Disposable Track", "modules": [{"title": "M1", "topics": [{"title": "T1"}]}]},
                headers=hdrs,
            )
        ).json()
        topic_id = track["modules"][0]["topics"][0]["id"]
        deleted_track = (await client.delete(f"/api/v1/learning/tracks/{track['id']}", headers={**hdrs, "If-Match": str(track["version"])})).json()
        perm_track = await client.delete(f"/api/v1/trash/learning_track/{track['id']}", headers={**hdrs, "If-Match": str(deleted_track["version"])})
        assert perm_track.status_code == 200

        with sf() as db:
            remaining_track_reg = db.scalar(
                select(func.count())
                .select_from(WorkspaceEntity)
                .where(WorkspaceEntity.id.in_([uuid.UUID(track["id"]), uuid.UUID(topic_id)]))
            )
            assert remaining_track_reg == 0

        # Empty Trash removes non-binary trashed items while skipping attachment safely
        emptied = (await client.post("/api/v1/trash/empty", headers=hdrs)).json()
        assert emptied["deletedCount"] >= 1
        assert emptied["skippedAttachmentsCount"] == 1

        # CSV Resource import preview & execution + formula neutralization in CSV export
        csv_text = "title,url,tags\n=cmd|'/c calc'!A0,https://github.com/fastapi/fastapi,python;api\nBadRow,javascript:alert(1),bad\n"
        prev = (
            await client.post(
                "/api/v1/imports/resources/preview",
                json={"mode": "csv", "rawText": csv_text},
                headers=hdrs,
            )
        ).json()
        assert prev["validCount"] == 1 and prev["invalidCount"] == 1

        imp_res = await client.post(
            "/api/v1/imports/resources",
            json={"mode": "csv", "rawText": csv_text, "sourceName": "bookmarks.csv"},
            headers={**hdrs, "Idempotency-Key": "imp-res-1"},
        )
        assert imp_res.status_code == 201 and imp_res.json()["importedCount"] == 1

        csv_exp = await client.get("/api/v1/exports/resources?format=csv")
        assert csv_exp.status_code == 200
        assert csv_exp.headers.get("x-export-scope") == "metadata-only"
        assert "'=cmd" in csv_exp.text

        # Markdown note import (with XSS neutralization) & export
        md_imp = await client.post(
            "/api/v1/imports/notes",
            json={
                "files": [
                    {"filename": "notes-a.md", "markdownText": "# Architecture\nHello <script>alert(1)</script> world"},
                    {"filename": "notes-b.md", "markdownText": "# Testing\nAll integration checks"},
                ]
            },
            headers={**hdrs, "Idempotency-Key": "imp-md-1"},
        )
        assert md_imp.status_code == 201 and md_imp.json()["importedCount"] == 2
        md_exp = await client.get("/api/v1/exports/notes?format=json")
        assert md_exp.status_code == 200
        assert md_exp.json()["isFullBackup"] is False
        exported_notes = md_exp.json()["notes"]
        for n in exported_notes:
            assert "<script" not in n["contentHtml"].lower()
        arch_note = next(n for n in exported_notes if n["title"] == "Architecture")
        assert "&lt;script&gt;" in arch_note["contentHtml"]

        # Meta, Bounded Snapshot truncation, and 501 deferred backup/migration endpoints
        meta = (await client.get("/api/v1/workspace/meta")).json()
        assert meta["ownerInitialized"] is True and meta["deferredCapabilities"]["zipBackupAndRestore"] == "deferred_phase_2_7"

        snap = (await client.get("/api/v1/workspace/snapshot?maxPerCollection=1")).json()
        assert snap["bounded"] is True and "notes" in snap["truncatedCollections"]
        assert len(snap["notes"]) == 1

        for path in ("/api/v1/backup/export", "/api/v1/backup/restore", "/api/v1/migration/indexeddb"):
            r_501 = await client.post(path, headers=hdrs)
            assert r_501.status_code == 501


@pytest.mark.anyio
async def test_atomic_batch_import(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    app = create_app(db_settings=test_settings, security_settings=AppSecuritySettings(environment="test"), engine=app_engine)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        csrf = await _unlock_owner(app_engine, client)
        headers = {"X-CSRF-Token": csrf, "Idempotency-Key": "fixture-batch"}
        path = "/api/v1/imports/batch"
        item = {"title": "batch note", "contentHtml": "<p><strong>Preserved</strong></p>"}
        invalid = {**item, "collectionId": str(uuid.uuid4())}
        failed = await client.post(path, headers=headers, json={"kind": "notes", "items": [item, invalid]})
        assert failed.status_code in (404, 422, 409)
        assert (await client.get("/api/v1/notes")).json()["total"] == 0
        body = {"kind": "notes", "items": [item, item]}
        # Stop a real worker after both rows and receipt reach PostgreSQL,
        # before commit. A fresh worker must execute exactly once.
        import asyncio
        import subprocess
        import sys
        from pathlib import Path
        worker = """
import os, sys
from sqlalchemy.orm import Session
from app.core.config import AppSecuritySettings, get_database_settings
from app.database.session import create_postgres_engine
from app.domains.lifecycle_service import import_batch
from app.schemas.workspace_lifecycle import NoteBatch
cfg = get_database_settings()
target = cfg.resolve_target(use_app_role=True, use_test_db=True)
if (target.host, target.port, target.database, target.user) != ("127.0.0.1", 5436, "siriusos_test", "siriusos_app"):
    sys.exit(2)
engine = create_postgres_engine(cfg, use_app_role=True, use_test_db=True)
with Session(engine) as db, db.begin():
    import_batch(db, NoteBatch.model_validate_json(sys.stdin.read()), "fixture-batch",
                 AppSecuritySettings(environment="test"))
    db.flush()
    os._exit(78)
"""
        import json
        interrupted = subprocess.run([sys.executable, "-c", worker], input=json.dumps(body),
                                     cwd=Path(__file__).resolve().parents[1],
                                     text=True, capture_output=True, timeout=30)
        assert interrupted.returncode == 78
        assert (await client.get("/api/v1/notes")).json()["total"] == 0
        results = await asyncio.gather(*(client.post(path, headers=headers, json=body) for _ in range(2)))
        assert sorted(r.headers["x-idempotent-replay"] for r in results) == ["false", "true"]
        first = results[0]
        assert first.json() == results[1].json()
        assert first.status_code == 201 and first.json()["imported"] == 2
        replay = await client.post(path, headers=headers, json=body)
        assert replay.headers["x-idempotent-replay"] == "true" and replay.json() == first.json()
        assert (await client.get("/api/v1/notes")).json()["total"] == 2
        detail = await client.get("/api/v1/notes/" + first.json()["createdIds"][0])
        assert detail.json()["contentHtml"] == item["contentHtml"]
        overview = (await client.get("/api/v1/workspace/snapshot?overview=true")).json()
        assert overview["overviewNoteCount"] == 2
        assert all("contentHtml" not in row and "revisions" not in row for row in overview["notes"])
        assert overview["overviewTrashCount"] == 0
        calendar = await client.get("/api/v1/learning/revision-calendar?start=2026-12-01&selected=2026-12-14")
        assert calendar.status_code == 200 and calendar.json()["selected"] == []
        resource = {"url": "https://example.org/reading", "title": "Reading"}
        resources = {"kind": "resources", "items": [resource, resource]}
        assert (await client.post(path, headers=headers, json=resources)).status_code == 409
        headers["Idempotency-Key"] = "fixture-links"
        saved = await client.post(path, headers=headers, json=resources)
        assert saved.status_code == 201 and saved.json()["skippedIndexes"] == [1]
        assert (await client.get("/api/v1/resources")).json()["total"] == 1
        assert (await client.post(path, headers=headers, json={"kind": "notes", "items": [item]*101})).status_code == 422
