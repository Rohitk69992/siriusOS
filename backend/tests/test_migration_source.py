from uuid import uuid4

import pytest
from sqlalchemy import select

from app.cli.migration_archive import ArchiveError, DOMAINS
from app.domains.migration_source import persist_new_workspace
from app.models.knowledge import Collection, Tag


def source_fixture():
    parent, child, tag = (str(uuid4()) for _ in range(3))
    times = {"createdAt": "2015-01-02T10:20:00+05:30", "updatedAt": "2016-01-02T10:20:00Z"}
    collection = dict(times, name="Synthetic", description="", icon="Folder", favorite=False, sortOrder=0)
    workspace = {name: [] for name in DOMAINS}
    workspace.update(schemaVersion=2, tags=[dict(times, id=tag, name="fixture")], collections=[
        dict(collection, id=child, parentId=parent), dict(collection, id=parent, parentId=None)])
    prefs = dict(ownerName="", theme="dark", density="default", updatedAt=times["updatedAt"],
                 pinnedItemRefs=[], reviewReflections={}, defaultCollectionId=child)
    return {"workspace.json": workspace, "preferences.json": prefs}


def test_transactional_relational_rehearsal(clean_test_db, app_engine):
    docs = source_fixture()
    with app_engine.begin() as conn:
        assert persist_new_workspace(conn, docs) == {"tags": 1, "collections": 2, "preferences": 1, "attachments": 0}
    with app_engine.connect() as conn:
        assert len(conn.scalars(select(Collection.id)).all()) == 2
        assert conn.scalar(select(Tag.created_at)).isoformat().startswith("2015-01-02")
        with pytest.raises(ArchiveError, match="existing preferences"):
            persist_new_workspace(conn, docs)


def test_unknown_fields_and_cycles_fail_before_writes(clean_test_db, app_engine):
    docs = source_fixture()
    rows = docs["workspace.json"]["collections"]
    rows[1]["parentId"] = rows[0]["id"]
    with app_engine.begin() as conn:
        with pytest.raises(ArchiveError, match="cyclic"):
            persist_new_workspace(conn, docs)
        assert conn.scalar(select(Tag.id)) is None
        rows[1]["parentId"] = None
        rows[0]["unmappedPersonalField"] = 42
        with pytest.raises(ArchiveError, match="unmapped"):
            persist_new_workspace(conn, docs)
        assert conn.scalar(select(Tag.id)) is None

@pytest.mark.parametrize("lost_response", [False, True])
def test_browser_to_postgres_and_private_files(clean_test_db, app_engine, app_session_factory, tmp_path, test_settings, lost_response):
    import os
    import subprocess
    from pathlib import Path
    from zipfile import ZipFile

    from app.cli.migration_archive import read_verified_archive
    from app.core.config import AppSecuritySettings
    from app.domains.migration_files import prepare_objects
    from app.domains.storage import Storage, verify
    from app.models.library import Attachment, FileObject

    import json
    fixture = mixed_source()
    expected_records = 3 + sum(len(items) for items in fixture["workspace.json"].values() if isinstance(items, list))
    (tmp_path / "fixture.json").write_text(json.dumps(fixture), encoding="utf8")
    run = subprocess.run(["node", "tests/migration-source.mjs"],
                         cwd=Path(__file__).resolve().parents[2],
                         env=dict(os.environ, SIRIUSOS_MIGRATION_FIXTURE_DIR=str(tmp_path)),
                         capture_output=True, timeout=120)
    assert run.returncode == 0, "Synthetic Chromium archive rehearsal failed"
    import time
    for line in run.stdout.decode().splitlines():
        if line.startswith("migration-sample ") and all(part.isdigit() for part in line.split()[1:]):
            print(line)
    import tracemalloc
    archive = tmp_path / "synthetic.zip"
    tracemalloc.start()
    started = time.perf_counter()
    try:
        docs = read_verified_archive(archive)
        _, high_water = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    print("validation-heap", high_water)
    print("validation-ms", round((time.perf_counter() - started) * 1000))
    store = Storage(AppSecuritySettings(environment="test", storage_root=tmp_path / "isolated-vault"))
    def interrupt(stage):
        import sys
        worker = subprocess.run([sys.executable, "-m", "tests.migration_crash_worker",
                                 str(archive), str(store.root), stage],
                                cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=90)
        diagnostic = worker.stdout.decode(errors="replace").splitlines()
        assert worker.returncode == 73, f"{stage} {diagnostic[-1] if diagnostic else worker.returncode}"

    for stage in ("before", "ingest", "published", "structured", "relationship", "reconcile"):
        interrupt(stage)
        with app_engine.connect() as conn:
            assert conn.scalar(select(Attachment.id)) is None
    with ZipFile(archive) as files:
        started = time.perf_counter()
        prepared = prepare_objects(files, docs, store, app_session_factory)
        print("publication-ms", round((time.perf_counter() - started) * 1000))
        # Repeating physical preparation after an interruption reuses verified bytes.
        assert prepare_objects(files, docs, store, app_session_factory) == prepared
    with app_engine.begin() as conn:
        assert conn.scalar(select(Attachment.id)) is None
    from app.cli.migration_rehearsal import execute
    manifest = docs["manifest.json"]
    args = (app_engine, store, archive, manifest["snapshotId"], manifest["sourceOrigin"])
    from fastapi.testclient import TestClient
    from app.main import create_app
    from app.api.v1.migration_rehearsal import router
    from app.auth.service import initialize_owner
    from app.auth.password import Argon2PasswordService
    import secrets
    import hashlib
    origin = manifest["sourceOrigin"]
    security = AppSecuritySettings(environment="test", storage_root=store.root, allowed_origins=[origin])
    password = secrets.token_urlsafe(32)
    initialize_owner(app_session_factory, username="owner", display_name="Synthetic", password=password,
                     confirm_password=password, password_service=Argon2PasswordService(), settings=security)
    app = create_app(db_settings=test_settings, security_settings=security, engine=app_engine)
    app.include_router(router)
    prefix = "/api/v1/imports/migration/"
    headers = {"Origin": origin, "Content-Type": "application/zip", "X-Source-Snapshot": manifest["snapshotId"]}
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.post(prefix + "preview", headers=headers, content=b"invalid").status_code == 401
        pre = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        unlocked = client.post("/api/v1/auth/unlock", json={"password": password},
                               headers={"Origin": origin, "X-CSRF-Token": pre})
        assert unlocked.status_code == 200
        assert client.post(prefix + "execute", headers=headers, content=b"invalid").status_code == 403
        headers["X-CSRF-Token"] = unlocked.json()["csrf_token"]
        payload = archive.read_bytes()
        started = time.perf_counter()
        preview = client.post(prefix + "preview", headers=headers, content=payload)
        print("preview-ms", round((time.perf_counter() - started) * 1000))
        assert preview.status_code == 200 and preview.json()["sourceRecords"] == expected_records
        headers["X-Confirm-Migration"] = "isolated-rehearsal"
        started = time.perf_counter()
        headers["X-Migration-Plan"] = "stale"
        assert client.post(prefix + "execute", headers=headers, content=payload).status_code == 422
        headers["X-Migration-Plan"] = preview.json()["approval"]
        if lost_response:
            import sys
            cli = [sys.executable, "-m", "app.cli.migration_rehearsal", str(archive),
                   "--test-vault", str(store.root), "--expected-origin", origin,
                   "--expected-snapshot", manifest["snapshotId"]]
            plan = subprocess.run([*cli, "--preview"], capture_output=True, timeout=90)
            assert plan.returncode == 0 and plan.stdout.decode().strip() == preview.json()["approval"]
            interrupt("committed")
        result = client.post(prefix + "execute", headers=headers, content=payload)
        print("execute-ms", round((time.perf_counter() - started) * 1000))
        assert result.status_code == 200
        assert result.json()["result"] == ("already imported" if lost_response else "imported")
        for source in docs["workspace.json"]["attachments"]:
            url = "/api/v1/attachments/" + source["id"]
            assert client.get(url).json()["lastReadPage"] == 2
            response = client.get(url + "/content")
            assert response.status_code == 200 and hashlib.sha256(response.content).hexdigest() == source["contentHash"]
    if os.getenv("RUN_STORAGE_BROWSER") == "1":
        from tests.migration_restart import verify_restarted_service
        app_engine.dispose()
        verify_restarted_service(store.root, password, docs, origin)
    from app.cli.migration_inventory import destination_inventory
    occupied = destination_inventory(archive, store)
    assert occupied["occupied"] and occupied["runState"] == "completed"
    assert occupied["matchingObjects"] == 1 and occupied["additionalBytes"] == 0
    assert occupied["identicalRows"] >= expected_records
    interrupt("rollback")
    assert execute(*args) == "already imported"
    with app_engine.connect() as conn:
        assert len(conn.scalars(select(Attachment.id)).all()) == 2
        objects = conn.execute(select(FileObject.__table__)).mappings().all()
        assert len(objects) == 1
        obj = objects[0]
        with verify(store.path(obj["content_hash"]), obj["content_hash"], obj["byte_size"]) as stream:
            assert stream.read(5) == b"%PDF-"

    from app.domains.migration_reconcile import differences
    with app_engine.connect() as conn:
        started = time.perf_counter()
        assert differences(conn, docs, store) == []
        print("reconcile-ms", round((time.perf_counter() - started) * 1000))
        path = store.path(obj["content_hash"])
        original = path.read_bytes()
        try:
            path.write_bytes(bytes([original[0] ^ 1]) + original[1:])
            assert "attachments.bytes" in differences(conn, docs, store)
        finally:
            path.write_bytes(original)
        conn.execute(Attachment.__table__.update().values(last_read_page=1))
        assert "attachments.last_read_page" in differences(conn, docs, store)
        conn.rollback()
    from app.cli.migration_rehearsal import rollback_isolated_run
    from app.models.workspace import SavedCustomView
    with app_engine.begin() as conn:
        added = conn.scalar(SavedCustomView.__table__.insert().values(
            module="tasks", name="Subsequent edit").returning(SavedCustomView.id))
    with pytest.raises(ArchiveError, match="destination changed"):
        rollback_isolated_run(app_engine, store, manifest["snapshotId"])
    with app_engine.begin() as conn:
        assert len(conn.scalars(select(Attachment.id)).all()) == 2
        conn.execute(SavedCustomView.__table__.delete().where(SavedCustomView.id == added))
    from app.models.owner import Owner, OwnerSession
    with app_engine.connect() as conn:
        owner_ids = set(conn.scalars(select(Owner.id)))
        session_ids = set(conn.scalars(select(OwnerSession.id)))
        assert owner_ids and session_ids
    if lost_response:
        replay = subprocess.run([*cli, "--approval", plan.stdout.decode().strip()], capture_output=True, timeout=90)
        assert replay.returncode == 0 and replay.stdout.strip() == b"already imported"
        undo = subprocess.run([*cli, "--rollback-isolated-run"], capture_output=True, timeout=90)
        assert undo.returncode == 0
    else:
        rollback_isolated_run(app_engine, store, manifest["snapshotId"])
    with app_engine.connect() as conn:
        assert set(conn.scalars(select(Owner.id))) == owner_ids
        assert set(conn.scalars(select(OwnerSession.id))) == session_ids
        assert conn.scalar(select(Attachment.id)) is None
        assert conn.scalar(select(FileObject.id)) == obj["id"]
        assert store.path(obj["content_hash"]).exists()


def mixed_source():
    docs = source_fixture()
    workspace = docs["workspace.json"]
    note, project, task, database = [str(uuid4()) for _ in range(4)]
    times = {"createdAt": "2018-01-01T00:00:00Z", "updatedAt": "2019-01-01T00:00:00Z"}
    workspace["notes"] = [dict(times, id=note, title="Synthetic", contentHtml="<p>α</p>", plainText="α",
                                linkedProjectIds=[project], tagIds=[workspace["tags"][0]["id"]],
                                revisions=[dict(id=str(uuid4()), timestamp=times["createdAt"], summary="first",
                                                title="Early", contentHtml="<p>Earlier</p>")])]
    workspace["projects"] = [dict(times, id=project, name="Synthetic", category="software", status="active",
                                   progressMode="tasks", milestones=[], logs=[], experiments=[])]
    workspace["tasks"] = [dict(times, id=task, title="Synthetic", status="todo", priority="medium",
                                projectId=project, noteIds=[note], subtasks=[
                                    dict(id=str(uuid4()), title="child", completed=True)])]
    workspace["databases"] = [dict(times, id=database, name="Fixture", icon="Table",
        properties=[dict(id="p-check", name="Done", type="checkbox")],
        records=[dict(times, id=str(uuid4()), values={"p-check": False})],
        views=[dict(id="v-table", name="Table", type="table")])]
    track, module, topic, resource, goal = [str(uuid4()) for _ in range(5)]
    start, end = "2019-01-01T00:00:00Z", "2019-01-01T00:10:00Z"
    workspace["resources"] = [dict(times, id=resource, title="Article", url="https://example.org/",
        normalizedUrl="https://example.org/", contentType="article", sourcePlatform="web",
        status="unread", priority="medium", relatedTopicIds=[topic])]
    workspace["inbox"] = [dict(times, id=str(uuid4()), kind="text", title="Captured", content="Text",
                               status="processed", convertedTo={"type": "note", "id": note})]
    workspace["learningTracks"] = [dict(times, id=track, name="Study", modules=[
        dict(id=module, title="Module", sortOrder=0, topics=[
            dict(id=topic, title="Topic", trackId=track, moduleId=module, competencyLevel=2,
                 resourceIds=[resource], practiceQuestions=[dict(id=str(uuid4()), prompt="Why?",
                     answer="Fixture", difficulty="easy")], revisionHistory=[dict(id=str(uuid4()),
                     timestamp=start, confidence=3, notes="Review", nextDate="2019-01-02")])])])]
    workspace["learningSessions"] = [dict(times, id=str(uuid4()), trackId=track, topicId=topic,
        startTime=start, endTime=end, durationMinutes=10)]
    workspace["goals"] = [dict(times, id=goal, title="Goal", horizon="monthly", status="in_progress",
        progressMode="tasks", projectIds=[project], trackIds=[track])]
    workspace["calendarEvents"] = [dict(times, id=str(uuid4()), title="Study", date="2019-01-01",
        startTime="10:00", endTime="10:10", allDay=False, category="academic", linkedEntity=dict(type="goal", id=goal))]
    workspace["focusSessions"] = [dict(id=str(uuid4()), title="Focus", focusDurationMinutes=10,
        breakDurationMinutes=5, startedAt=start, endedAt=end, elapsedSeconds=600, status="completed",
        taskId=task, topicId=topic, createdAt=start)]
    workspace["activities"] = [dict(id=str(uuid4()), action="Read", entityType="note", entityId=note,
                                    entityTitle="Synthetic", timestamp=start)]
    workspace["savedViews"] = [dict(id=str(uuid4()), module="tasks", name="View", filters={"done": False})]
    docs["preferences.json"]["reviewReflections"] = {"2019-01": dict(periodKey="2019-01", periodType="monthly",
        observations="Test", nextPriorities="Next", updatedAt=start)}
    docs["preferences.json"]["pinnedItemRefs"] = [{"type": "note", "id": note}]
    workspace["notes"][0]["contentHtml"] = "<p>LaTeX $x^2 + y^2$</p>"
    workspace["notes"][0]["plainText"] = "LaTeX $x^2 + y^2$"
    workspace["notes"].append(dict(times, id=str(uuid4()), title="Backlink", contentHtml="<p>Linked</p>",
                                    plainText="Linked", linkedNoteIds=[note]))
    workspace["tasks"][0]["recurrence"] = {"frequency": "weekly", "interval": 1, "daysOfWeek": [1]}
    workspace["tasks"].append(dict(times, id=str(uuid4()), title="Dependent", priority="medium",
                                   status="todo", dependencyIds=[task], deletedAt=end))
    workspace["projects"][0]["milestones"] = [dict(id=str(uuid4()), title="First", completed=False)]
    workspace["goals"][0]["archivedAt"] = end
    docs["preferences.json"]["quickScratchpad"] = "Synthetic scratchpad"
    return docs


def test_graph_and_history(clean_test_db, app_engine):
    from app.database.base import Base
    docs = mixed_source()
    with app_engine.begin() as conn:
        persist_new_workspace(conn, docs)
    with app_engine.connect() as conn:
        from app.domains.migration_reconcile import differences
        assert differences(conn, docs, None) == []
        tables = Base.metadata.tables
        assert conn.scalar(select(tables["custom_database_record_values"].c.value_boolean)) is False
        assert conn.scalar(select(tables["note_revisions"].c.title)) == "Early"
        assert conn.scalar(select(tables["task_subtasks"].c.completed))
        assert len(conn.scalars(select(tables["entity_relations"].c.id)).all()) == 4


def test_field_discrepancies(clean_test_db, app_engine):
    from app.domains.migration_reconcile import differences
    from sqlalchemy import text
    docs = source_fixture()
    with app_engine.begin() as conn:
        persist_new_workspace(conn, docs)
        assert not differences(conn, docs, None)
        for statement, finding in [
            ("UPDATE tags SET color = 'red'", "tags.color"),
            ("DELETE FROM tags", "tags.count"),
            ("UPDATE tags SET id = gen_random_uuid()", "tags.identity"),
            ("UPDATE collections SET parent_id = NULL", "collections.parent_id"),
            ("UPDATE collections SET created_at = now()", "collections.created_at"),
        ]:
            point = conn.begin_nested()
            conn.execute(text(statement))
            assert finding in differences(conn, docs, None)
            point.rollback()


def test_migration_coordinator_excludes_overlap(clean_test_db, app_engine, app_session_factory, tmp_path):
    from app.domains.storage import Storage, Unavailable
    from app.core.config import AppSecuritySettings
    vault = Storage(AppSecuritySettings(environment="test", storage_root=tmp_path / "coordination"))
    from app.cli.migration_rehearsal import exclusive_run, execute, rollback_isolated_run
    from concurrent.futures import ThreadPoolExecutor

    def competing_worker():
        with exclusive_run(app_engine):
            return True

    with ThreadPoolExecutor(max_workers=1) as pool:
        with exclusive_run(app_engine):
            with pytest.raises(ArchiveError, match="already active"):
                pool.submit(competing_worker).result(timeout=10)
            for snapshot in ("same", "same", "different"):
                with pytest.raises(ArchiveError, match="already active"):
                    pool.submit(execute, app_engine, None, None, snapshot, "synthetic").result(timeout=10)
            with pytest.raises(ArchiveError, match="already active"):
                pool.submit(rollback_isolated_run, app_engine, None, "same").result(timeout=10)
            with pytest.raises(Unavailable, match="Migration in progress"):
                pool.submit(vault.finalize_pending_deletion, app_session_factory, uuid4()).result(timeout=10)
            with app_session_factory() as db, pytest.raises(Unavailable, match="Migration in progress"):
                vault.inspect(db, apply=True)
        assert pool.submit(competing_worker).result(timeout=10)


def test_preflight_conflicts_and_stale_approval(clean_test_db, app_engine, tmp_path):
    from app.cli.migration_rehearsal import approval_digest
    from app.domains.migration_source import rows_for_workspace
    from app.domains.storage import Storage
    from app.core.config import AppSecuritySettings
    docs = mixed_source()
    rows = docs["workspace.json"]
    rows["resources"].append(dict(rows["resources"][0], id=str(uuid4())))
    with pytest.raises(ArchiveError, match="duplicate normalized_url"):
        rows_for_workspace(docs)
    rows["resources"].pop()
    rows["tasks"][0]["projectId"] = str(uuid4())
    with pytest.raises(ArchiveError, match="missing target"):
        rows_for_workspace(docs)
    store = Storage(AppSecuritySettings(environment="test", storage_root=tmp_path / "approval"))
    docs["manifest.json"] = {"snapshotId": "synthetic", "sourceOrigin": "http://127.0.0.1"}
    with app_engine.begin() as conn:
        before = approval_digest(conn, docs, store)
        conn.execute(Tag.__table__.insert().values(name="later"))
        assert approval_digest(conn, docs, store) != before


def test_historical_fields_undefined_defaults_and_all_typed_database_cells(
    clean_test_db, app_engine, app_session_factory, tmp_path
):
    import hashlib
    import io
    import json
    from uuid import UUID, uuid5
    from zipfile import ZipFile

    from pypdf import PdfWriter

    from app.cli.migration_archive import read_verified_archive
    from app.cli.migration_rehearsal import approval_digest, execute
    from app.core.config import AppSecuritySettings
    from app.domains.database_service import get_database
    from app.domains.migration_reconcile import differences
    from app.domains.storage import Storage

    times = {"createdAt": "2019-06-01T08:00:00Z", "updatedAt": "2020-01-01T00:00:00Z"}
    col_id, tag_id, note_id, res_id, task_id, proj_id, att_id, db_id, rec1_id, rec2_id, track_id, mod_id, topic_id = [
        str(uuid4()) for _ in range(13)
    ]
    pdf_buf = io.BytesIO()
    pdf_writer = PdfWriter()
    pdf_writer.add_blank_page(width=72, height=72)
    pdf_writer.write(pdf_buf)
    pdf_bytes = pdf_buf.getvalue()
    pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()

    # Historical early-Phase-1 (e41bc42) preferences plus explicitly undefined optional fields
    prefs = {
        "ownerName": "HistoricalOwner",
        "theme": "dark",
        "density": "compact",
        "textScale": "md",
        "reducedMotion": True,
        "motionPreference": None,
        "sidebarCollapsed": False,
        "sidebarCompact": True,
        "sidebarWidth": None,
        "utilityRailWidth": None,
        "quickScratchpad": None,
        "defaultResourceView": "list",
        "defaultCollectionId": None,
        "timezone": "Asia/Kolkata",
        "dateFormat": "DD MMM YYYY",
        "dashboardWidgets": [
            {"id": "priorities", "title": "Today's Priorities", "visible": True, "order": 0},
            {"id": "upcoming_schedule", "title": "Upcoming Schedule", "visible": True, "order": 1},
        ],
        "shortcuts": {"commandPalette": "ctrl+k"},
        "revisionIntervalsDays": [1, 3, 7],
        "updatedAt": times["updatedAt"],
    }

    workspace = {
        "schemaVersion": 1,
        "tags": [{"id": tag_id, "name": "math-legacy"}],
        "collections": [{"id": col_id, "name": "Sparse Folder", "sortOrder": None}],
        "attachments": [
            {
                "id": att_id,
                "name": "legacy-note.pdf",
                "originalName": "legacy-note.pdf",
                "sizeBytes": len(pdf_bytes),
                "fileKind": "pdf",
                "contentHash": pdf_sha,
                "lastReadPage": None,
                "readingProgressPct": None,
                "extractedTextSnippet": None,
            }
        ],
        "resources": [
            dict(
                times,
                id=res_id,
                title="Sparse Paper",
                url="https://arxiv.org/abs/1706.03762",
                normalizedUrl="https://arxiv.org/abs/1706.03762",
                contentType="paper",
                sourcePlatform="arxiv",
            )
        ],
        "notes": [
            {
                "id": note_id,
                "title": "Editor Math & Blocks",
                "contentHtml": (
                    "<p>Inline <span data-type=\"inline-math\" "
                    "data-latex=\"a &lt; b &amp; b &gt; c &amp;&amp; f'(x) = &quot;ok&quot;\"></span></p>"
                    "<div data-type=\"block-math\" "
                    "data-latex=\"\\nabla_{\\theta} \\mathcal{L}(\\theta) = \\sum_{i&lt;n} x_i\"></div>"
                    "<math xmlns=\"http://www.w3.org/1998/Math/MathML\" display=\"block\">"
                    "<mrow><msup><mi>E</mi><mn>2</mn></msup></mrow></math>"
                    "<details open=\"true\" class=\"rounded\"><summary>Proof</summary>"
                    "<div class=\"pt-2\"><p>QED</p></div></details>"
                    "<ul data-type=\"taskList\"><li data-checked=\"true\" data-type=\"taskItem\">"
                    "<label><input type=\"checkbox\" checked=\"checked\"><span></span></label>"
                    "<div><p>Checked</p></div></li></ul>"
                ),
                "plainText": "Inline Proof QED Checked",
                "revisions": [
                    {
                        "id": str(uuid4()),
                        "timestamp": times["createdAt"],
                        "summary": "Math rev",
                        "title": "Empty rev",
                        "contentHtml": "",
                    }
                ],
            }
        ],
        "tasks": [
            {
                "id": task_id,
                "title": "Sparse Task",
                "pinnedToday": None,
                "sortOrder": None,
                "subtasks": [{"id": str(uuid4()), "title": "First subtask"}],
            }
        ],
        "projects": [
            {
                "id": proj_id,
                "name": "Sparse Project",
                "milestones": [{"id": str(uuid4()), "title": "M1"}],
            }
        ],
        "learningTracks": [
            {
                "id": track_id,
                "name": "Sparse Track",
                "modules": [
                    {
                        "id": mod_id,
                        "title": "Mod 1",
                        "topics": [{"id": topic_id, "title": "Sparse Topic"}],
                    }
                ],
            }
        ],
        "databases": [
            {
                "id": db_id,
                "name": "All 11 Types",
                "icon": "Table2",
                "properties": [
                    {"id": "p-text", "name": "Text", "type": "text"},
                    {"id": "p-long", "name": "Long", "type": "long_text"},
                    {"id": "p-null", "name": "Optional", "type": "text"},
                    {"id": "p-missing", "name": "Absent", "type": "text"},
                    {"id": "p-num", "name": "Num", "type": "number"},
                    {"id": "p-date", "name": "Date", "type": "date"},
                    {"id": "p-bool", "name": "Done", "type": "checkbox"},
                    {"id": "p-sel", "name": "Sel", "type": "select", "options": ["Alpha", "Beta"]},
                    {"id": "p-msel", "name": "MSel", "type": "multi_select", "options": ["Tag1", "Tag2"]},
                    {"id": "p-url", "name": "Url", "type": "url"},
                    {"id": "p-stat", "name": "Stat", "type": "status", "options": ["Todo", "Done"]},
                    {"id": "p-rel-note", "name": "NoteRel", "type": "relation", "relationTarget": "notes"},
                    {"id": "p-rel-any", "name": "AnyRel", "type": "relation"},
                    {"id": "p-file", "name": "File", "type": "file"},
                ],
                "records": [
                    {
                        "id": rec1_id,
                        **times,
                        "values": {
                            "p-text": "hello",
                            "p-long": "line1\nline2",
                            "p-num": 42.5,
                            "p-date": "2026-12-06",
                            "p-bool": False,
                            "p-sel": "Alpha",
                            "p-msel": ["Tag1", "Tag2"],
                            "p-url": "https://example.com",
                            "p-stat": "Done",
                            "p-rel-note": note_id,
                            "p-rel-any": res_id,
                            "p-file": att_id,
                        },
                    },
                    {
                        "id": rec2_id,
                        **times,
                        "values": {
                            "p-text": "",
                            "p-long": "",
                            "p-null": None,
                            "p-num": "",
                            "p-date": "",
                            "p-bool": True,
                            "p-sel": "",
                            "p-msel": [],
                            "p-url": "",
                            "p-stat": "",
                            "p-rel-note": "",
                            "p-rel-any": "",
                            "p-file": "",
                        },
                    },
                ],
                "views": [
                    {"id": "v-table", "name": "All", "type": "table", "groupByPropertyId": "", "sortDir": ""},
                    {"id": "v-board", "name": "Board", "type": "board", "groupByPropertyId": "p-stat"},
                ],
            }
        ],
    }

    blobs = [
        {
            "id": att_id,
            "archivePath": "objects/" + pdf_sha,
            "updatedAt": times["updatedAt"],
            "sizeBytes": len(pdf_bytes),
            "mimeType": "application/pdf",
            "sha256": pdf_sha,
        }
    ]
    undefined_map = {
        "workspace.json": [
            ["collections", 0, "sortOrder"],
            ["attachments", 0, "lastReadPage"],
            ["attachments", 0, "readingProgressPct"],
            ["attachments", 0, "extractedTextSnippet"],
            ["tasks", 0, "pinnedToday"],
            ["tasks", 0, "sortOrder"],
        ],
        "preferences.json": [
            ["motionPreference"],
            ["sidebarWidth"],
            ["utilityRailWidth"],
            ["quickScratchpad"],
        ],
        "meta.json": [],
    }
    entries = {
        "workspace.json": json.dumps(workspace).encode(),
        "preferences.json": json.dumps(prefs).encode(),
        "meta.json": json.dumps({"initialized": True, "createdAt": times["createdAt"]}).encode(),
        "blobs.json": json.dumps(blobs).encode(),
        "undefined.json": json.dumps(undefined_map).encode(),
        "objects/" + pdf_sha: pdf_bytes,
    }
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in entries.items()}
    snapshot_id = hashlib.sha256(json.dumps(sorted(hashes.items()), separators=(",", ":")).encode()).hexdigest()
    origin = "http://127.0.0.1:4175"
    manifest = {
        "format": "siriusos-backup-zip",
        "formatVersion": 2,
        "purpose": "migration",
        "sourceOrigin": origin,
        "databaseVersion": 1,
        "workspaceSchemaVersion": 1,
        "snapshotId": snapshot_id,
        "exportedAt": times["updatedAt"],
        "checksums": hashes,
        "recordCounts": {k: len(v) for k, v in workspace.items() if isinstance(v, list)},
    }
    archive_path = tmp_path / "historical.zip"
    with ZipFile(archive_path, "x") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
        archive.writestr("manifest.json", json.dumps(manifest))

    docs = read_verified_archive(archive_path)
    store = Storage(AppSecuritySettings(environment="test", storage_root=tmp_path / "vault"))
    with app_engine.connect() as conn:
        approval = approval_digest(conn, docs, store)
    assert execute(app_engine, store, archive_path, snapshot_id, origin, approval=approval) == "imported"

    with app_engine.connect() as conn:
        assert differences(conn, docs, store) == []
        from app.models.notes import Note, NoteRevision
        from app.models.workspace import WorkspacePreferences as WPrefs

        assert conn.scalar(select(WPrefs.motion_preference)) == "reduced"
        assert conn.scalar(select(Note.content_html).where(Note.id == UUID(note_id))) == workspace["notes"][0]["contentHtml"]
        assert conn.scalar(select(NoteRevision.content_html)) == ""

    with app_session_factory() as db:
        hydrated = get_database(db, UUID(db_id))
        by_id = {str(r.id): r.values for r in hydrated.records}
        assert by_id[rec1_id]["p-num"] == 42.5
        assert by_id[rec1_id]["p-bool"] is False
        assert by_id[rec1_id]["p-url"] == "https://example.com"
        assert by_id[rec1_id]["p-msel"] == ["Tag1", "Tag2"]
        assert by_id[rec1_id]["p-rel-note"] == note_id
        assert by_id[rec1_id]["p-rel-any"] == res_id
        assert by_id[rec1_id]["p-file"] == att_id
        assert by_id[rec2_id]["p-text"] is None
        sparse = next(r for r in hydrated.records if str(r.id) == rec2_id)
        assert set(sparse.empty_text_keys) == {"p-text", "p-long"}
        assert "p-null" not in sparse.missing_keys and sparse.values["p-null"] is None
        assert "p-missing" in sparse.missing_keys
        assert by_id[rec2_id]["p-bool"] is True
        assert by_id[rec2_id]["p-msel"] == []
        assert by_id[rec2_id]["p-rel-any"] is None


def test_independent_reconciler_isolation_and_omission_detection(clean_test_db, app_engine):
    import ast
    from pathlib import Path
    from sqlalchemy import text
    from app.domains import migration_reconcile
    from app.domains.migration_reconcile import differences, reconcile

    src = Path(migration_reconcile.__file__).read_text(encoding="utf8")
    tree = ast.parse(src)
    imported_modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported_modules.add(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imported_modules.add(alias.name)
    forbidden = {
        "app.domains.migration_source",
        "app.domains.migration_graph",
        "app.domains.migration_validation",
        "app.domains.database_service",
    }
    assert not (imported_modules & forbidden)

    docs = mixed_source()
    # Add a custom database cell with all core types so cell omission/slot corruption is tested
    note_id = docs["workspace.json"]["notes"][0]["id"]
    docs["workspace.json"]["databases"][0]["properties"].extend(
        [
            {"id": "p-num", "name": "Num", "type": "number"},
            {"id": "p-rel", "name": "Rel", "type": "relation", "relationTarget": "notes"},
        ]
    )
    docs["workspace.json"]["databases"][0]["records"][0]["values"].update({"p-num": 7, "p-rel": note_id})
    with app_engine.begin() as conn:
        persist_new_workspace(conn, docs)
        assert differences(conn, docs, None) == []

        # Verify independent omission detection across tables, relations, prefs, and typed cells
        for statement, expected_err in [
            ("DELETE FROM entity_relations", "entity_relations.count"),
            ("DELETE FROM pinned_items", "pinned_items.count"),
            ("DELETE FROM review_reflections", "review_reflections.count"),
            ("DELETE FROM note_revisions", "note_revisions.count"),
            ("DELETE FROM learning_practice_questions", "learning_practice_questions.count"),
            ("DELETE FROM learning_revision_attempts", "learning_revision_attempts.count"),
            ("UPDATE workspace_preferences SET motion_preference = 'reduced'", "workspace_preferences.motion_preference"),
            ("DELETE FROM custom_database_record_values WHERE value_boolean IS NOT NULL", "custom_database_record_values.value"),
            ("UPDATE custom_database_record_values SET value_number = 999 WHERE value_number IS NOT NULL", "custom_database_record_values.value"),
            ("DELETE FROM custom_database_record_values WHERE value_relation_entity_id IS NOT NULL", "custom_database_record_values.value"),
        ]:
            point = conn.begin_nested()
            conn.execute(text(statement))
            found = differences(conn, docs, None)
            assert expected_err in found, f"{statement} -> {found}"
            with pytest.raises(ArchiveError, match=expected_err.split(".")[0]):
                reconcile(conn, docs, None)
            point.rollback()

        # Verify unrecognized source field in archive is flagged even if missing from planner
        docs_with_extra = mixed_source()
        docs_with_extra["workspace.json"]["notes"][0]["unknownLegacyField"] = "dropped"
        assert "notes.unmapped_unknownLegacyField" in differences(conn, docs_with_extra, None)


def test_chromium_tiptap_math_and_undefined_roundtrip(clean_test_db, app_engine, tmp_path):
    import json
    import os
    import subprocess
    from pathlib import Path
    from zipfile import ZipFile
    from app.cli.migration_archive import read_verified_archive
    from app.cli.migration_rehearsal import approval_digest, execute
    from app.core.config import AppSecuritySettings
    from app.domains.migration_reconcile import differences
    from app.domains.storage import Storage

    fixture = mixed_source()
    math_html = (
        "<p>Formula <span data-type=\"inline-math\" "
        "data-latex=\"a &lt; b &amp; b &gt; c &amp;&amp; f'(x) = &quot;ok&quot;\"></span></p>"
        "<div data-type=\"block-math\" "
        "data-latex=\"\\nabla_{\\theta} \\mathcal{L}(\\theta) = \\sum_{i&lt;n} x_i\"></div>"
    )
    fixture["workspace.json"]["notes"][0]["contentHtml"] = math_html
    fixture["workspace.json"]["notes"][0]["plainText"] = "Formula"
    fixture["workspace.json"]["calendarEvents"].append(
        {
            "id": str(uuid4()),
            "title": "All Day Legacy",
            "description": "",
            "date": "2020-02-02",
            "allDay": True,
            "category": "academic",
            "createdAt": "2020-02-01T00:00:00Z",
            "updatedAt": "2020-02-01T00:00:00Z",
        }
    )
    (tmp_path / "fixture.json").write_text(json.dumps(fixture), encoding="utf8")
    run = subprocess.run(
        ["node", "tests/migration-source.mjs"],
        cwd=Path(__file__).resolve().parents[2],
        env=dict(os.environ, SIRIUSOS_MIGRATION_FIXTURE_DIR=str(tmp_path), RUN_MIGRATION_LARGE="0"),
        capture_output=True,
        timeout=120,
    )
    assert run.returncode == 0, run.stderr.decode(errors="replace")
    archive = tmp_path / "synthetic.zip"
    docs = read_verified_archive(archive)
    assert ["attachments", 0, "lastOpenedAt"] in docs["undefined.json"]["workspace.json"]
    store = Storage(AppSecuritySettings(environment="test", storage_root=tmp_path / "vault"))
    manifest = docs["manifest.json"]
    with app_engine.connect() as conn:
        approval = approval_digest(conn, docs, store)
    assert execute(app_engine, store, archive, manifest["snapshotId"], manifest["sourceOrigin"], approval=approval) == "imported"
    with app_engine.connect() as conn:
        assert differences(conn, docs, store) == []


def _build_migration_archive_with_attachments(path, attachments_spec, *, origin="http://127.0.0.1:4175"):
    import hashlib
    import json
    from zipfile import ZipFile

    docs = mixed_source()
    ws = docs["workspace.json"]
    note_id = ws["notes"][0]["id"]
    col_id = ws["collections"][0]["id"]
    tag_id = ws["tags"][0]["id"]
    db = ws["databases"][0]
    times = {"createdAt": "2020-01-01T00:00:00Z", "updatedAt": "2021-01-01T00:00:00Z"}

    blobs = []
    entries = {}
    first_att_id = None
    for spec in attachments_spec:
        att_id = str(uuid4())
        if first_att_id is None:
            first_att_id = att_id
        raw = spec["bytes"]
        sha = hashlib.sha256(raw).hexdigest()
        obj_path = "objects/" + sha
        entries[obj_path] = raw
        row = {
            **times,
            "id": att_id,
            "name": spec["name"],
            "originalName": spec["originalName"],
            "mimeType": spec["mimeType"],
            "sizeBytes": len(raw),
            "fileKind": spec["fileKind"],
            "contentHash": sha,
            "collectionId": col_id if spec.get("link_collection", True) else None,
            "tagIds": [tag_id] if spec.get("link_tag", True) else [],
            "favorite": bool(spec.get("favorite", False)),
            "lastOpenedAt": times["updatedAt"],
        }
        ws["attachments"].append(row)
        blobs.append(
            {
                "id": att_id,
                "archivePath": obj_path,
                "updatedAt": times["updatedAt"],
                "sizeBytes": len(raw),
                "mimeType": spec["mimeType"],
                "sha256": sha,
            }
        )

    if first_att_id is not None:
        ws["notes"][0]["attachmentIds"] = [first_att_id]
        db["properties"].append({"id": "p-file", "name": "Attachment", "type": "file"})
        db["records"][0]["values"]["p-file"] = first_att_id

    entries.update(
        {
            "workspace.json": json.dumps(ws).encode(),
            "preferences.json": json.dumps(docs["preferences.json"]).encode(),
            "meta.json": json.dumps({"initialized": True, "createdAt": times["createdAt"]}).encode(),
            "blobs.json": json.dumps(blobs).encode(),
            "undefined.json": json.dumps({"workspace.json": [], "preferences.json": [], "meta.json": []}).encode(),
        }
    )
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in entries.items()}
    snapshot_id = hashlib.sha256(json.dumps(sorted(hashes.items()), separators=(",", ":")).encode()).hexdigest()
    manifest = {
        "format": "siriusos-backup-zip",
        "formatVersion": 2,
        "purpose": "migration",
        "sourceOrigin": origin,
        "databaseVersion": 1,
        "workspaceSchemaVersion": 2,
        "snapshotId": snapshot_id,
        "exportedAt": times["updatedAt"],
        "checksums": hashes,
        "recordCounts": {k: len(v) for k, v in ws.items() if isinstance(v, list)},
    }
    with ZipFile(path, "x") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
        archive.writestr("manifest.json", json.dumps(manifest))
    return snapshot_id, ws["attachments"]


def test_zip_attachment_migration_preserves_metadata_relationships_and_bytes(
    clean_test_db, app_engine, app_session_factory, test_settings, tmp_path
):
    import io
    import secrets
    from zipfile import ZIP_DEFLATED, ZipFile
    from fastapi.testclient import TestClient
    from pypdf import PdfWriter
    from app.auth.password import Argon2PasswordService
    from app.auth.service import initialize_owner
    from app.cli.migration_archive import read_verified_archive
    from app.cli.migration_inventory import destination_inventory
    from app.core.config import AppSecuritySettings
    from app.domains.migration_reconcile import differences
    from app.domains.migration_source import rows_for_workspace
    from app.domains.storage import Storage
    from app.main import create_app
    from app.api.v1.migration_rehearsal import router

    pdf_buf = io.BytesIO()
    pdf = PdfWriter()
    pdf.add_blank_page(width=72, height=72)
    pdf.write(pdf_buf)
    pdf_bytes = pdf_buf.getvalue()

    zip_buf = io.BytesIO()
    with ZipFile(zip_buf, mode="w", compression=ZIP_DEFLATED) as zf:
        zf.writestr("folder/notes.txt", b"Preserved ZIP attachment bytes")
    zip_bytes = zip_buf.getvalue()

    archive = tmp_path / "zip-migration.zip"
    origin = "http://127.0.0.1:4175"
    snapshot_id, expected_atts = _build_migration_archive_with_attachments(
        archive,
        [
            {
                "name": "Project Archive Bundle",
                "originalName": "bundle.zip",
                "mimeType": "application/x-zip-compressed",
                "fileKind": "other",
                "bytes": zip_bytes,
                "favorite": True,
            },
            {
                "name": "Reference PDF",
                "originalName": "paper.pdf",
                "mimeType": "application/pdf",
                "fileKind": "pdf",
                "bytes": pdf_bytes,
                "link_collection": False,
                "link_tag": False,
            },
        ],
        origin=origin,
    )
    zip_att_id = expected_atts[0]["id"]

    docs = read_verified_archive(archive)
    store = Storage(AppSecuritySettings(environment="test", storage_root=tmp_path / "vault"))
    rows_for_workspace(docs, allowed_extensions=store.types)
    assert destination_inventory(archive, store)["mappingBlocked"] is False

    pw = secrets.token_urlsafe(24)
    sec = AppSecuritySettings(environment="test", storage_root=store.root, allowed_origins=[origin])
    initialize_owner(
        app_session_factory,
        username="owner",
        display_name="Owner",
        password=pw,
        confirm_password=pw,
        password_service=Argon2PasswordService(),
        settings=sec,
    )
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    app.include_router(router)
    headers = {"Origin": origin, "Content-Type": "application/zip", "X-Source-Snapshot": snapshot_id}
    with TestClient(app, base_url="http://127.0.0.1") as client:
        pre = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        headers["X-CSRF-Token"] = client.post(
            "/api/v1/auth/unlock", json={"password": pw}, headers={"Origin": origin, "X-CSRF-Token": pre}
        ).json()["csrf_token"]
        preview = client.post("/api/v1/imports/migration/preview", headers=headers, content=archive.read_bytes())
        assert preview.status_code == 200
        preview_body = preview.json()
        assert preview_body["mappingBlocked"] is False and "approval" in preview_body

        exec_res = client.post(
            "/api/v1/imports/migration/execute",
            headers={
                **headers,
                "X-Confirm-Migration": "isolated-rehearsal",
                "X-Migration-Plan": preview_body["approval"],
            },
            content=archive.read_bytes(),
        )
        assert exec_res.status_code == 200 and exec_res.json()["result"] == "imported"

        with app_engine.connect() as conn:
            assert differences(conn, docs, store) == []

        meta = client.get(f"/api/v1/attachments/{zip_att_id}").json()
        assert meta["name"] == "Project Archive Bundle"
        assert meta["originalName"] == "bundle.zip"
        assert meta["fileKind"] == "other"
        assert meta["mimeType"] == "application/x-zip-compressed"
        assert meta["favorite"] is True
        assert meta["collectionId"] is not None
        assert len(meta["tagIds"]) == 1

        dl = client.get(f"/api/v1/attachments/{zip_att_id}/download")
        assert dl.status_code == 200 and dl.content == zip_bytes
        assert dl.headers["content-type"].startswith("application/x-zip-compressed")
        assert dl.headers["content-disposition"].startswith("attachment; filename=")


@pytest.mark.parametrize(
    "spec",
    [
        {"name": "Tool", "originalName": "tool.exe", "mimeType": "application/x-msdownload", "fileKind": "other"},
        {"name": "FakeMime", "originalName": "bad.zip", "mimeType": "text/plain", "fileKind": "other"},
        {"name": "WrongKind", "originalName": "badkind.zip", "mimeType": "application/zip", "fileKind": "doc"},
        {"name": "GenericMime", "originalName": "ambig.zip", "mimeType": "application/octet-stream", "fileKind": "other"},
    ],
)
def test_unsupported_attachment_formats_detected_during_migration_preview(
    clean_test_db, app_engine, app_session_factory, test_settings, tmp_path, spec
):
    import secrets
    from fastapi.testclient import TestClient
    from app.auth.password import Argon2PasswordService
    from app.auth.service import initialize_owner
    from app.cli.migration_archive import read_verified_archive
    from app.cli.migration_inventory import destination_inventory
    from app.core.config import AppSecuritySettings
    from app.domains.migration_source import rows_for_workspace
    from app.domains.storage import Storage
    from app.main import create_app
    from app.models.library import Attachment, FileObject
    from app.api.v1.migration_rehearsal import router

    archive = tmp_path / "unsupported-preview.zip"
    origin = "http://127.0.0.1:4175"
    snapshot_id, _ = _build_migration_archive_with_attachments(
        archive,
        [{**spec, "bytes": b"PK\x05\x06" + b"\x00" * 18}],
        origin=origin,
    )
    docs = read_verified_archive(archive)
    store = Storage(AppSecuritySettings(environment="test", storage_root=tmp_path / "vault"))

    with pytest.raises(ArchiveError, match="unsupported attachment format"):
        rows_for_workspace(docs, allowed_extensions=store.types)
    assert destination_inventory(archive, store)["mappingBlocked"] is True

    pw = secrets.token_urlsafe(24)
    sec = AppSecuritySettings(environment="test", storage_root=store.root, allowed_origins=[origin])
    initialize_owner(
        app_session_factory,
        username="owner",
        display_name="Owner",
        password=pw,
        confirm_password=pw,
        password_service=Argon2PasswordService(),
        settings=sec,
    )
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    app.include_router(router)
    headers = {"Origin": origin, "Content-Type": "application/zip", "X-Source-Snapshot": snapshot_id}
    with TestClient(app, base_url="http://127.0.0.1") as client:
        pre = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        headers["X-CSRF-Token"] = client.post(
            "/api/v1/auth/unlock", json={"password": pw}, headers={"Origin": origin, "X-CSRF-Token": pre}
        ).json()["csrf_token"]
        preview = client.post("/api/v1/imports/migration/preview", headers=headers, content=archive.read_bytes())
        assert preview.status_code == 200
        preview_body = preview.json()
        assert preview_body["mappingBlocked"] is True
        assert "approval" not in preview_body

        exec_res = client.post(
            "/api/v1/imports/migration/execute",
            headers={**headers, "X-Confirm-Migration": "isolated-rehearsal"},
            content=archive.read_bytes(),
        )
        assert exec_res.status_code == 422

    with app_engine.connect() as conn:
        assert conn.scalar(select(Attachment.id)) is None
        assert conn.scalar(select(FileObject.id)) is None
