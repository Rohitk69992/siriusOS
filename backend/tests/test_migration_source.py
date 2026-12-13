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

def test_browser_to_postgres_and_private_files(clean_test_db, app_engine, app_session_factory, tmp_path, test_settings):
    import os
    import subprocess
    from pathlib import Path
    from zipfile import ZipFile

    from app.cli.migration_archive import read_verified_archive
    from app.core.config import AppSecuritySettings
    from app.domains.migration_files import prepare_objects
    from app.domains.storage import Storage, verify
    from app.models.library import Attachment, FileObject

    run = subprocess.run(["node", "tests/migration-source.mjs"],
                         cwd=Path(__file__).resolve().parents[2],
                         env=dict(os.environ, SIRIUSOS_MIGRATION_FIXTURE_DIR=str(tmp_path)),
                         capture_output=True, timeout=120)
    assert run.returncode == 0, "Synthetic Chromium archive rehearsal failed"
    import time
    for line in run.stdout.decode().splitlines():
        if line.startswith("migration-sample ") and all(part.isdigit() for part in line.split()[1:]):
            print(line)
    started = time.perf_counter()
    archive = tmp_path / "synthetic.zip"
    docs = read_verified_archive(archive)
    print("validation-ms", round((time.perf_counter() - started) * 1000))
    store = Storage(AppSecuritySettings(environment="test", storage_root=tmp_path / "isolated-vault"))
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
        assert preview.status_code == 200 and preview.json()["sourceRecords"] == 3
        headers["X-Confirm-Migration"] = "isolated-rehearsal"
        started = time.perf_counter()
        result = client.post(prefix + "execute", headers=headers, content=payload)
        print("execute-ms", round((time.perf_counter() - started) * 1000))
        assert result.status_code == 200 and result.json()["result"] == "imported"
        for source in docs["workspace.json"]["attachments"]:
            url = "/api/v1/attachments/" + source["id"]
            assert client.get(url).json()["lastReadPage"] == 2
            response = client.get(url + "/content")
            assert response.status_code == 200 and hashlib.sha256(response.content).hexdigest() == source["contentHash"]
    if os.getenv("RUN_STORAGE_BROWSER") == "1":
        from tests.migration_restart import verify_restarted_service
        app_engine.dispose()
        verify_restarted_service(store.root, password, docs, origin)
    assert execute(*args) == "already imported"
    with app_engine.connect() as conn:
        assert len(conn.scalars(select(Attachment.id)).all()) == 2
        objects = conn.execute(select(FileObject.__table__)).mappings().all()
        assert len(objects) == 1
        obj = objects[0]
        with verify(store.path(obj["content_hash"]), obj["content_hash"], obj["byte_size"]) as stream:
            assert stream.read(5) == b"%PDF-"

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
    rollback_isolated_run(app_engine, store, manifest["snapshotId"])
    with app_engine.connect() as conn:
        assert conn.scalar(select(Attachment.id)) is None
        assert conn.scalar(select(FileObject.id)) == obj["id"]
        assert store.path(obj["content_hash"]).exists()


def test_graph_and_history(clean_test_db, app_engine):
    from app.database.base import Base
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
    with app_engine.begin() as conn:
        persist_new_workspace(conn, docs)
    with app_engine.connect() as conn:
        tables = Base.metadata.tables
        assert conn.scalar(select(tables["custom_database_record_values"].c.value_boolean)) is False
        assert conn.scalar(select(tables["note_revisions"].c.title)) == "Early"
        assert conn.scalar(select(tables["task_subtasks"].c.completed))
        assert len(conn.scalars(select(tables["entity_relations"].c.id)).all()) == 4
