from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import hashlib
import uuid

import httpx
import pytest
from sqlalchemy import Engine, select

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
async def test_workflow_a_vault_collections_tags_and_inbox(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    app = create_app(db_settings=test_settings, security_settings=AppSecuritySettings(environment="test"), engine=app_engine)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        csrf = await _unlock_owner(app_engine, client)
        hdrs = {"X-CSRF-Token": csrf}

        # Collection tree & cycle guard
        col_root = (
            await client.post("/api/v1/collections", json={"name": "Research", "favorite": True}, headers=hdrs)
        ).json()
        col_child = (
            await client.post(
                "/api/v1/collections",
                json={"name": "Systems", "parentId": col_root["id"]},
                headers=hdrs,
            )
        ).json()
        tree = (await client.get("/api/v1/collections/tree")).json()
        assert len(tree) == 1 and tree[0]["children"][0]["id"] == col_child["id"]

        r_cycle = await client.patch(
            f"/api/v1/collections/{col_root['id']}",
            json={"parentId": col_child["id"]},
            headers={**hdrs, "If-Match": f'"{col_root["version"]}"'},
        )
        assert r_cycle.status_code == 422

        # Tag dedupe (case-insensitive)
        t1 = (await client.post("/api/v1/tags", json={"name": "Distributed"}, headers=hdrs)).json()
        t2_dup = await client.post("/api/v1/tags", json={"name": "  distributed  "}, headers=hdrs)
        assert t2_dup.status_code == 200
        assert t2_dup.json()["id"] == t1["id"]

        # Classify URL without external network
        cls_r = await client.post(
            "/api/v1/resources/classify-url",
            json={"url": "https://youtu.be/dQw4w9WgXcQ?si=tracking123"},
            headers=hdrs,
        )
        assert cls_r.status_code == 200
        assert cls_r.json()["sourcePlatform"] == "youtube"
        assert cls_r.json()["normalizedUrl"] == "https://youtube.com/watch?v=dQw4w9WgXcQ"

        # Resource creation + normalized URL dedupe + Idempotency-Key replay
        res_payload = {
            "url": "https://www.youtube.com/watch?v=abc123XYZ&utm_source=feed&si=noise",
            "collectionId": col_child["id"],
            "tagIds": [t1["id"]],
        }
        r_res = await client.post(
            "/api/v1/resources",
            json=res_payload,
            headers={**hdrs, "Idempotency-Key": "res-create-1"},
        )
        assert r_res.status_code == 201
        assert r_res.headers.get("etag") == '"1"'
        res_id = r_res.json()["id"]

        # Exact Idempotency-Key replay returns stored response
        r_replay = await client.post(
            "/api/v1/resources",
            json=res_payload,
            headers={**hdrs, "Idempotency-Key": "res-create-1"},
        )
        assert r_replay.status_code == 201
        assert r_replay.headers.get("x-idempotent-replay") == "true"
        assert r_replay.json()["id"] == res_id

        # Same key + different payload -> 409 conflict
        r_mismatch = await client.post(
            "/api/v1/resources",
            json={"url": "https://example.com/other"},
            headers={**hdrs, "Idempotency-Key": "res-create-1"},
        )
        assert r_mismatch.status_code == 409

        # Different URL variant normalizing identically without idempotency key -> 409 conflict
        r_dup = await client.post(
            "/api/v1/resources",
            json={"url": "https://youtu.be/abc123XYZ?si=another"},
            headers=hdrs,
        )
        assert r_dup.status_code == 409

        # Descendant collection query finds child resource from root collection
        listed_desc = (
            await client.get(f"/api/v1/resources?collectionId={col_root['id']}&includeDescendants=true")
        ).json()
        assert listed_desc["total"] == 1 and listed_desc["items"][0]["id"] == res_id

        # Bulk resource actions
        r_bulk = await client.post(
            "/api/v1/resources/bulk",
            json={"ids": [res_id], "action": "set_status", "status": "completed"},
            headers=hdrs,
        )
        assert r_bulk.status_code == 200 and r_bulk.json()["affectedCount"] == 1

        # Inbox create + transactional conversion to Resource, Note & Task
        ib_res = (
            await client.post(
                "/api/v1/inbox",
                json={"kind": "url", "url": "https://arxiv.org/abs/2601.12345", "content": "Must read"},
                headers=hdrs,
            )
        ).json()
        conv_r = await client.post(
            f"/api/v1/inbox/{ib_res['id']}/convert",
            json={"targetType": "resource", "collectionId": col_root["id"]},
            headers={**hdrs, "Idempotency-Key": "conv-1"},
        )
        assert conv_r.status_code == 201
        conv_data = conv_r.json()
        assert conv_data["convertedType"] == "resource"
        assert conv_data["inboxItem"]["status"] == "processed"
        assert conv_data["inboxItem"]["convertedTo"]["type"] == "resource"

        # Double conversion without idempotency key rejected 409
        conv_twice = await client.post(
            f"/api/v1/inbox/{ib_res['id']}/convert",
            json={"targetType": "note"},
            headers=hdrs,
        )
        assert conv_twice.status_code == 409


@pytest.mark.anyio
async def test_workflow_b_notes_graph_revisions_and_library_metadata(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    app = create_app(db_settings=test_settings, security_settings=AppSecuritySettings(environment="test"), engine=app_engine)
    sf = create_session_factory(app_engine)

    # Seed one FileObject + Attachment metadata row for library API & deferred download tests
    att_id = uuid.uuid4()
    fobj_id = uuid.uuid4()
    digest = hashlib.sha256(b"sirius-test-pdf").hexdigest()
    with sf() as db:
        db.add(
            FileObject(
                id=fobj_id,
                storage_key=f"test/{att_id}.pdf",
                content_hash=digest,
                byte_size=2048,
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
                name="OS Architecture Spec",
                original_name="os-arch.pdf",
                mime_type="application/pdf",
                size_bytes=2048,
                file_kind="pdf",
                content_hash=digest,
                extracted_text_snippet="Single-owner PostgreSQL design",
            )
        )
        db.commit()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        csrf = await _unlock_owner(app_engine, client)
        hdrs = {"X-CSRF-Token": csrf}

        # Create Note B then Note A linking to B via HTML wiki link span
        note_b = (await client.post("/api/v1/notes", json={"title": "Target Concept"}, headers=hdrs)).json()
        html_with_link = f'<p>References <span data-wiki-link="true" data-note-id="{note_b["id"]}">Target Concept</span></p>'
        r_a = await client.post(
            "/api/v1/notes",
            json={"title": "Source Note", "contentHtml": html_with_link, "attachmentIds": [str(att_id)]},
            headers=hdrs,
        )
        assert r_a.status_code == 201
        note_a = r_a.json()
        assert note_b["id"] in note_a["linkedNoteIds"]
        assert str(att_id) in note_a["attachmentIds"]

        # Create revision snapshot v1, mutate with ETag, stale If-Match rejected 412, restore creates non-destructive backup
        rev_v1 = (
            await client.post(
                f"/api/v1/notes/{note_a['id']}/revisions",
                json={"summary": "Baseline"},
                headers=hdrs,
            )
        ).json()

        r_stale = await client.patch(
            f"/api/v1/notes/{note_a['id']}",
            json={"title": "Should Fail"},
            headers={**hdrs, "If-Match": '"999"'},
        )
        assert r_stale.status_code == 412

        r_upd = await client.patch(
            f"/api/v1/notes/{note_a['id']}",
            json={"title": "Modified Note Title", "contentHtml": "<p>Changed content</p>"},
            headers={**hdrs, "If-Match": '"1"'},
        )
        assert r_upd.status_code == 200
        assert r_upd.json()["version"] == 2
        assert r_upd.headers.get("etag") == '"2"'

        r_restore = await client.post(
            f"/api/v1/notes/{note_a['id']}/revisions/{rev_v1['id']}/restore",
            json={"expectedVersion": 2},
            headers=hdrs,
        )
        assert r_restore.status_code == 200
        restored = r_restore.json()
        assert restored["title"] == "Source Note"
        assert restored["version"] == 3
        assert len(restored["revisions"]) >= 2  # Original baseline + pre-restore safety snapshot

        # Graph & Backlinks
        bl = (await client.get(f"/api/v1/graph/backlinks/note/{note_b['id']}")).json()
        assert any(item["sourceId"] == note_a["id"] for item in bl["items"])

        graph = (await client.get("/api/v1/graph")).json()
        assert len(graph["nodes"]) >= 3 and len(graph["edges"]) >= 2

        # Library metadata read/update + stats + explicit 501 on deferred binary upload/content
        stats = (await client.get("/api/v1/attachments/stats")).json()
        assert stats["totalActiveFiles"] == 1 and stats["binaryStorageStatus"] == "deferred_phase_2_4"

        att_patch = await client.patch(
            f"/api/v1/attachments/{att_id}",
            json={"lastReadPage": 12, "totalPages": 40, "favorite": True},
            headers={**hdrs, "If-Match": '"1"'},
        )
        assert att_patch.status_code == 200
        assert att_patch.json()["readingProgressPct"] == 30.0

        r_up_501 = await client.post("/api/v1/attachments/upload", json={}, headers=hdrs)
        assert r_up_501.status_code == 501
        r_dl_501 = await client.get(f"/api/v1/attachments/{att_id}/content")
        assert r_dl_501.status_code == 501


@pytest.mark.anyio
async def test_knowledge_concurrency_races(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
) -> None:
    app = create_app(db_settings=test_settings, security_settings=AppSecuritySettings(environment="test"), engine=app_engine)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        csrf = await _unlock_owner(app_engine, client)
        hdrs = {"X-CSRF-Token": csrf}

        # 1) Concurrent duplicate normalized URL creation -> exactly one 201, one 409
        r1, r2 = await asyncio.gather(
            client.post("/api/v1/resources", json={"url": "https://example.com/race?utm_source=a"}, headers=hdrs),
            client.post("/api/v1/resources", json={"url": "https://www.example.com/race/?utm_medium=b"}, headers=hdrs),
        )
        assert sorted([r1.status_code, r2.status_code]) == [201, 409]

        # 2) Concurrent note optimistic concurrency race -> one wins (200), one gets 412
        note = (await client.post("/api/v1/notes", json={"title": "Race Note"}, headers=hdrs)).json()
        n1, n2 = await asyncio.gather(
            client.patch(f"/api/v1/notes/{note['id']}", json={"title": "Winner A"}, headers={**hdrs, "If-Match": '"1"'}),
            client.patch(f"/api/v1/notes/{note['id']}", json={"title": "Winner B"}, headers={**hdrs, "If-Match": '"1"'}),
        )
        assert sorted([n1.status_code, n2.status_code]) == [200, 412]

        # 3) Concurrent mutual collection hierarchy cycle -> one succeeds, one fails 422 cleanly
        c_a = (await client.post("/api/v1/collections", json={"name": "Col A"}, headers=hdrs)).json()
        c_b = (await client.post("/api/v1/collections", json={"name": "Col B"}, headers=hdrs)).json()
        c1, c2 = await asyncio.gather(
            client.patch(
                f"/api/v1/collections/{c_a['id']}",
                json={"parentId": c_b["id"]},
                headers={**hdrs, "If-Match": f'"{c_a["version"]}"'},
            ),
            client.patch(
                f"/api/v1/collections/{c_b['id']}",
                json={"parentId": c_a["id"]},
                headers={**hdrs, "If-Match": f'"{c_b["version"]}"'},
            ),
        )
        assert sorted([c1.status_code, c2.status_code]) == [200, 422]

        # 4) Concurrent inbox double-conversion -> one 201, one 409
        ib = (
            await client.post("/api/v1/inbox", json={"kind": "text", "title": "Race Inbox", "content": "Hello"}, headers=hdrs)
        ).json()
        ic1, ic2 = await asyncio.gather(
            client.post(f"/api/v1/inbox/{ib['id']}/convert", json={"targetType": "task"}, headers=hdrs),
            client.post(f"/api/v1/inbox/{ib['id']}/convert", json={"targetType": "note"}, headers=hdrs),
        )
        assert sorted([ic1.status_code, ic2.status_code]) == [201, 409]
