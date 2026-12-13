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
                headers={**hdrs, "If-Match": str(note_a["version"])},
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

        # Library metadata read/update + stats + invalid media and unavailable bytes
        stats = (await client.get("/api/v1/attachments/stats")).json()
        assert stats["totalActiveFiles"] == 1 and stats["binaryStorageStatus"] == "private_local"

        att_patch = await client.patch(
            f"/api/v1/attachments/{att_id}",
            json={"lastReadPage": 12, "totalPages": 40, "favorite": True},
            headers={**hdrs, "If-Match": '"1"'},
        )
        assert att_patch.status_code == 200
        assert att_patch.json()["readingProgressPct"] == 30.0

        r_up_415 = await client.post("/api/v1/attachments/upload", json={}, headers=hdrs)
        assert r_up_415.status_code == 415
        r_dl_503 = await client.get(f"/api/v1/attachments/{att_id}/content")
        assert r_dl_503.status_code == 503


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


@pytest.mark.anyio
async def test_persistent_storage(clean_test_db, app_engine, test_settings, tmp_path):
    import asyncio
    import hashlib
    from app.domains.storage import Storage
    from app.database.session import transaction_scope

    sec = AppSecuritySettings(environment="test",storage_root=tmp_path/"vault",storage_quota_bytes=200000)
    app = create_app(db_settings=test_settings,security_settings=sec,engine=app_engine)
    store = app.state.storage = Storage(sec)
    base = "/api/v1/attachments"
    upload = base+"/upload"
    data = b"example"*20000
    files = {"file":("example.txt",data,"text/plain")}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://127.0.0.1") as client:
        assert (await client.post(upload,files=files)).status_code == 401
        csrf = await _unlock_owner(app_engine,client)
        h = {"X-CSRF-Token":csrf,"Origin":"http://127.0.0.1:5173"}
        assert (await client.post(upload,files=files)).status_code == 403
        for name,body,mime,status in [
            ("bad.exe",b"MZ","application/octet-stream",415),
            ("bad.pdf",b"%PDF-1.7","application/pdf",422),
            ("../bad.txt",b"unsafe","text/plain",422),
            ("bad.txt",b"","text/plain",422),
            ("bad.png",b"broken","image/png",422),
            ("bad.txt",b"bad","image/jpeg",415),
        ]:
            r = await client.post(upload,files={"file":(name,body,mime)},headers=h)
            assert r.status_code == status
        retry = {**h,"Idempotency-Key":"synthetic-request-0001"}
        a,b = await asyncio.gather(*(client.post(upload,files=files,headers=headers) for headers in [retry,h]))
        assert a.status_code == 201
        assert b.status_code == 201
        assert a.json()["id"] != b.json()["id"]
        assert a.json()["fileObjectId"] == b.json()["fileObjectId"]
        assert (await client.post(upload,files=files,headers=retry)).json()["id"] == a.json()["id"]
        assert (await client.post(upload,files={"file":("other.txt",b"x"*120000,"text/plain")},headers=h)).status_code == 507
        assert not list(store.staging.iterdir())
        digest = hashlib.sha256(data).hexdigest()
        path = store.path(digest)
        assert path.read_bytes() == data
        for result in (a,b):
            url = base+"/"+result.json()["id"]
            content = url+"/content"
            assert (await client.get(url+"/download")).content == data
            head = await client.head(content)
            assert int(head.headers["content-length"]) == len(data)
            assert (await client.get(content,headers={"If-None-Match":head.headers["etag"]})).status_code == 304
            for interval,expected in [("0-0",data[:1]),("-9",data[-9:]),("100-",data[100:]),("999999-",None),("1-2,5-6",None)]:
                part = await client.get(content,headers={"Range":"bytes="+interval})
                assert part.status_code == (416 if expected is None else 206)
                assert part.content == (expected or b"")
            assert (await client.delete(url,headers=h)).status_code == 428
            trash = "/api/v1/trash/attachment/"+result.json()["id"]
            for restore in (True,False):
                meta = await client.get(url)
                deleted = await client.delete(url,headers={**h,"If-Match":meta.headers["etag"]})
                assert deleted.status_code == 200
                assert (await client.get(content)).status_code == 404
                guard = {**h,"If-Match":deleted.headers["etag"]}
                if restore:
                    assert (await client.post(trash+"/restore",headers=guard)).status_code == 200
                else:
                    assert (await client.delete(trash,headers=guard)).status_code == 200
            assert path.exists() == (result is a)
            with transaction_scope(app.state.session_factory) as db:
                stats = store.inspect(db,apply=True)
                assert stats["removed"] == 0
        assert not path.exists()


@pytest.mark.anyio
async def test_storage_failures(clean_test_db, app_engine, test_settings, tmp_path, monkeypatch):
    import os
    from app.domains import storage
    from app.database.session import transaction_scope
    from starlette.requests import ClientDisconnect
    from filelock import Timeout

    sec = AppSecuritySettings(environment="test", storage_root=tmp_path/"vault", storage_slots=1,
                              storage_max_file_bytes=1200000,max_upload_request_bytes=1048576)
    app = create_app(db_settings=test_settings,security_settings=sec,engine=app_engine)
    store = app.state.storage = storage.Storage(sec)
    url = "/api/v1/attachments/upload"
    data = b"synthetic test"
    files = {"file":("notes.txt",data,"text/plain")}
    def report(apply=False):
        with transaction_scope(app.state.session_factory) as db:
            return store.inspect(db,apply=apply)
    def fail(*args,**kwargs):
        raise OSError("synthetic I/O fault")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://127.0.0.1") as client:
        h = {"X-CSRF-Token":await _unlock_owner(app_engine,client),"Origin":"http://127.0.0.1:5173"}
        for override in [{"Origin":"https://untrusted.invalid"},{"X-CSRF-Token":"invalid"}]:
            assert (await client.post(url,headers={**h,**override},files=files)).status_code==403
        with store.slot():
            assert (await client.post(url,headers=h,files=files)).status_code==429
            with pytest.raises(Timeout):
                report(True)
        assert (await client.post(url,headers=h,files=list(files.items())*2)).status_code==422
        raw = httpx.Request("POST","http://127.0.0.1",files={"file":("sample.txt",b"a"*1100000,"text/plain")})
        headers = {**h,"Content-Type":raw.headers["content-type"]}
        body = raw.read()
        async def chunks(interrupt):
            for offset in range(0,len(body),8192):
                yield body[offset:offset+8192]
                if interrupt:
                    raise ClientDisconnect()
        assert (await client.post(url,headers=headers,content=chunks(True))).status_code==400
        assert (await client.post(url,headers=headers,content=chunks(False))).status_code==413
        with monkeypatch.context() as m:
            m.setattr(sec,"storage_max_file_bytes",4)
            assert (await client.post(url,headers=h,files=files)).status_code==413
        with monkeypatch.context() as m:
            m.setattr(sec,"storage_free_bytes",2**62)
            assert (await client.post(url,headers=h,files=files)).status_code==507
        for module, name in [(storage.tempfile,"NamedTemporaryFile"),(storage.os,"fsync"),(storage.os,"link")]:
            with monkeypatch.context() as m:
                m.setattr(module,name,fail)
                err=await client.post(url,headers=h,files=files)
                assert err.status_code==503 and "synthetic I/O" not in err.text
                assert not list(store.staging.iterdir())
                assert report()["objects"]==0
        with monkeypatch.context() as m:
            m.setattr(storage,"register_workspace_entity",fail)
            err=await client.post(url,headers=h,files=files)
            assert err.status_code==503 and "synthetic I/O" not in err.text
            assert not list(store.staging.iterdir())
            snap = report()
            assert snap["objects"] == 1 and snap["pendingPublications"] == 1 and snap["untracked"] == 0
        app.state.storage = storage.Storage(sec)
        saved = await client.post(url,headers=h,files=files)
        assert saved.status_code==201 and report()["untracked"]==0 and report()["pendingPublications"]==0
        path = store.path(hashlib.sha256(data).hexdigest())
        target = "/api/v1/attachments/"+saved.json()["id"]+"/content"
        assert (await client.get(target,headers={"Range":"bytes=2-4","If-Range":'"old"'})).content==data
        # A duplicate upload must not create metadata for a physically absent ready object.
        path.unlink()
        duplicate_missing = await client.post(url, headers=h, files=files)
        assert duplicate_missing.status_code == 503
        path.write_bytes(data)  # restore known-good synthetic bytes
        path.write_bytes(b"x"*len(data))
        assert (await client.get(target)).status_code==503
        assert report(True)["unhealthy"]==1 and path.exists()
        path.unlink()
        assert (await client.head(target)).status_code==503
        assert report()["unhealthy"]==1
        stale = store.staging/"expired.part"
        stale.write_bytes(data)
        os.utime(stale,(1,1))
        assert report()["staleParts"]==1 and stale.exists()
        assert report(True)["removed"]==1 and not stale.exists()
        await client.post("/api/v1/auth/logout",headers=h)
        assert (await client.get(target)).status_code==401
        assert (await client.post(url,headers=h,files=files)).status_code==401


@pytest.mark.parametrize("bad",["../x.pdf",r"C:\temp\x.txt","CON.txt","bad\r\n.txt","x%2ft.txt","/tmp/x.md","x\u202etxt.pdf"])
def test_unsafe_storage_names(bad):
    from app.core.exceptions import DomainValidationError
    from app.domains.storage import filename
    with pytest.raises(DomainValidationError):
        filename(bad)
