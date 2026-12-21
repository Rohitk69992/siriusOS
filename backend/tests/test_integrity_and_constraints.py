from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.database.session import transaction_scope
from app.models import (
    Attachment,
    Collection,
    CustomDatabase,
    CustomDatabaseProperty,
    CustomDatabaseRecord,
    CustomDatabaseRecordValue,
    CustomDatabaseView,
    EntityRelation,
    FileObject,
    Goal,
    LearningTrack,
    LearningTrackPrerequisite,
    Note,
    Owner,
    Resource,
    Tag,
    Task,
    TaskDependency,
    TaskSubtask,
    WorkspaceEntity,
    WorkspacePreferences,
)


def _register_entity(session: Session, entity_type: str) -> uuid.UUID:
    eid = uuid.uuid4()
    session.add(WorkspaceEntity(id=eid, entity_type=entity_type))
    session.flush()
    return eid


def test_single_owner_and_single_preferences_enforced(app_session: Session) -> None:
    app_session.add(
        Owner(
            username="sirius-owner",
            display_name="Owner",
            password_hash="argon2id$placeholder-hash-only",
        )
    )
    app_session.flush()

    app_session.begin_nested()
    app_session.add(
        Owner(
            username="second-owner",
            display_name="Intruder",
            password_hash="argon2id$placeholder-hash-only",
        )
    )
    with pytest.raises(IntegrityError):
        app_session.flush()
    app_session.rollback()

    # Re-create first owner after session rollback, verify preferences singleton too
    app_session.add(WorkspacePreferences())
    app_session.flush()
    app_session.add(WorkspacePreferences(owner_name="Second"))
    with pytest.raises(IntegrityError):
        app_session.flush()


def test_canonical_tag_normalization_and_uniqueness(app_session: Session) -> None:
    app_session.add(Tag(name="postgresql"))
    app_session.flush()

    for bad_tag in ("PostgreSQL", " postgresql ", "   "):
        with pytest.raises(IntegrityError):
            with app_session.begin_nested():
                app_session.add(Tag(name=bad_tag))
                app_session.flush()

    with pytest.raises(IntegrityError):
        with app_session.begin_nested():
            app_session.add(Tag(name="postgresql"))
            app_session.flush()


def test_resource_url_dedup_active_only_and_scheme_check(app_session: Session) -> None:
    r1_id = _register_entity(app_session, "resource")
    r1 = Resource(
        id=r1_id,
        title="Postgres Docs",
        url="https://www.postgresql.org/docs/",
        normalized_url="postgresql.org/docs",
        content_type="documentation",
        source_platform="docs",
    )
    app_session.add(r1)
    app_session.flush()

    # Active duplicate normalized_url must fail
    with pytest.raises(IntegrityError):
        with app_session.begin_nested():
            r2_id = _register_entity(app_session, "resource")
            app_session.add(
                Resource(
                    id=r2_id,
                    title="Duplicate",
                    url="https://www.postgresql.org/docs/#top",
                    normalized_url="postgresql.org/docs",
                    content_type="documentation",
                    source_platform="docs",
                )
            )
            app_session.flush()

    # Non-HTTP(S) URL scheme must fail
    with pytest.raises(IntegrityError):
        with app_session.begin_nested():
            bad_id = _register_entity(app_session, "resource")
            app_session.add(
                Resource(
                    id=bad_id,
                    title="Unsafe",
                    url="javascript:alert(1)",
                    normalized_url="unsafe",
                    content_type="website",
                    source_platform="web",
                )
            )
            app_session.flush()

    # Soft-deleting r1 frees normalized_url for clean re-capture
    r1.deleted_at = datetime.now(timezone.utc)
    app_session.flush()

    r3_id = _register_entity(app_session, "resource")
    app_session.add(
        Resource(
            id=r3_id,
            title="Re-captured Postgres Docs",
            url="https://www.postgresql.org/docs/",
            normalized_url="postgresql.org/docs",
            content_type="documentation",
            source_platform="docs",
        )
    )
    app_session.flush()


def test_hierarchy_cycle_prevention_on_collections_notes_and_goals(app_session: Session) -> None:
    # Collections 3-node cycle
    c1, c2, c3 = (_register_entity(app_session, "collection") for _ in range(3))
    col1 = Collection(id=c1, name="Root")
    col2 = Collection(id=c2, name="Child", parent_id=c1)
    col3 = Collection(id=c3, name="Grandchild", parent_id=c2)
    app_session.add_all([col1, col2, col3])
    app_session.flush()

    with pytest.raises(IntegrityError):
        with app_session.begin_nested():
            col1.parent_id = c3
            app_session.flush()

    # Notes 3-node cycle
    n1, n2, n3 = (_register_entity(app_session, "note") for _ in range(3))
    note1 = Note(id=n1, title="N1")
    note2 = Note(id=n2, title="N2", parent_id=n1)
    note3 = Note(id=n3, title="N3", parent_id=n2)
    app_session.add_all([note1, note2, note3])
    app_session.flush()

    with pytest.raises(IntegrityError):
        with app_session.begin_nested():
            note1.parent_id = n3
            app_session.flush()

    # Goals 3-node cycle
    g1, g2, g3 = (_register_entity(app_session, "goal") for _ in range(3))
    goal1 = Goal(id=g1, title="G1")
    goal2 = Goal(id=g2, title="G2", parent_goal_id=g1)
    goal3 = Goal(id=g3, title="G3", parent_goal_id=g2)
    app_session.add_all([goal1, goal2, goal3])
    app_session.flush()

    with pytest.raises(IntegrityError):
        with app_session.begin_nested():
            goal1.parent_goal_id = g3
            app_session.flush()


def test_dag_cycle_prevention_on_tasks_and_learning_tracks(app_session: Session) -> None:
    t1, t2, t3 = (_register_entity(app_session, "task") for _ in range(3))
    app_session.add_all([Task(id=t1, title="T1"), Task(id=t2, title="T2"), Task(id=t3, title="T3")])
    app_session.flush()

    app_session.add_all(
        [
            TaskDependency(task_id=t1, depends_on_task_id=t2),
            TaskDependency(task_id=t2, depends_on_task_id=t3),
        ]
    )
    app_session.flush()

    with pytest.raises(IntegrityError):
        with app_session.begin_nested():
            app_session.add(TaskDependency(task_id=t3, depends_on_task_id=t1))
            app_session.flush()

    l1, l2 = (_register_entity(app_session, "learning_track") for _ in range(2))
    app_session.add_all([LearningTrack(id=l1, name="L1"), LearningTrack(id=l2, name="L2")])
    app_session.flush()
    app_session.add(LearningTrackPrerequisite(track_id=l1, prerequisite_track_id=l2))
    app_session.flush()

    with pytest.raises(IntegrityError):
        with app_session.begin_nested():
            app_session.add(LearningTrackPrerequisite(track_id=l2, prerequisite_track_id=l1))
            app_session.flush()


def test_custom_database_template_keys_cross_db_isolation_and_cell_type_trigger(
    app_session: Session,
) -> None:
    db_a_id = _register_entity(app_session, "database")
    db_b_id = _register_entity(app_session, "database")
    app_session.add_all(
        [
            CustomDatabase(id=db_a_id, name="Bookshelf"),
            CustomDatabase(id=db_b_id, name="OtherDB"),
        ]
    )
    app_session.flush()

    prop_title = CustomDatabaseProperty(
        database_id=db_a_id,
        property_key="p-title",
        name="Title",
        property_type="text",
        sort_order=0,
    )
    prop_rating = CustomDatabaseProperty(
        database_id=db_a_id,
        property_key="col-rating",
        name="Rating",
        property_type="number",
        sort_order=1,
    )
    prop_url = CustomDatabaseProperty(
        database_id=db_a_id,
        property_key="col-url",
        name="Source URL",
        property_type="url",
        sort_order=2,
    )
    prop_rel = CustomDatabaseProperty(
        database_id=db_a_id,
        property_key="col-task",
        name="Related Task",
        property_type="relation",
        relation_target="tasks",
        sort_order=3,
    )
    prop_other_db = CustomDatabaseProperty(
        database_id=db_b_id,
        property_key="p-title",
        name="Other Title",
        property_type="text",
    )
    app_session.add_all([prop_title, prop_rating, prop_url, prop_rel, prop_other_db])
    app_session.add(
        CustomDatabaseView(database_id=db_a_id, view_key="v-table", name="Table", view_type="table")
    )
    rec_a = CustomDatabaseRecord(database_id=db_a_id, sort_order=0)
    app_session.add(rec_a)
    app_session.flush()

    # Valid number cell succeeds
    app_session.add(
        CustomDatabaseRecordValue(
            database_id=db_a_id,
            record_id=rec_a.id,
            property_id=prop_rating.id,
            value_number=Decimal("4.5"),
        )
    )
    app_session.flush()

    # Mismatched slot (text into number property) rejected by PL/pgSQL trigger
    with pytest.raises(IntegrityError):
        with app_session.begin_nested():
            app_session.add(
                CustomDatabaseRecordValue(
                    database_id=db_a_id,
                    record_id=rec_a.id,
                    property_id=prop_title.id,
                    value_number=Decimal("10"),
                )
            )
            app_session.flush()

    # Invalid URL rejected by cell trigger
    with pytest.raises(IntegrityError):
        with app_session.begin_nested():
            app_session.add(
                CustomDatabaseRecordValue(
                    database_id=db_a_id,
                    record_id=rec_a.id,
                    property_id=prop_url.id,
                    value_text="not-a-url",
                )
            )
            app_session.flush()

    # Cross-DB composite FK violation rejected
    with pytest.raises(IntegrityError):
        with app_session.begin_nested():
            app_session.add(
                CustomDatabaseRecordValue(
                    database_id=db_a_id,
                    record_id=rec_a.id,
                    property_id=prop_other_db.id,
                    value_text="Cross DB breach",
                )
            )
            app_session.flush()

    # Relation target type mismatch (note inserted when property expects tasks) rejected
    note_id = _register_entity(app_session, "note")
    app_session.add(Note(id=note_id, title="Note A"))
    app_session.flush()
    with pytest.raises(IntegrityError):
        with app_session.begin_nested():
            app_session.add(
                CustomDatabaseRecordValue(
                    database_id=db_a_id,
                    record_id=rec_a.id,
                    property_id=prop_rel.id,
                    value_relation_entity_type="note",
                    value_relation_entity_id=note_id,
                )
            )
            app_session.flush()


def test_cross_module_relations_restrict_delete_fts_and_version_bump(
    app_session: Session,
) -> None:
    note_id = _register_entity(app_session, "note")
    res_id = _register_entity(app_session, "resource")
    att_id = _register_entity(app_session, "attachment")
    task_id = _register_entity(app_session, "task")

    note = Note(
        id=note_id,
        title="MVCC Architecture",
        content_html="<p>PostgreSQL multi-version concurrency control notes.</p>",
        plain_text="PostgreSQL multi-version concurrency control notes.",
    )
    res = Resource(
        id=res_id,
        title="MVCC Paper",
        url="https://example.org/mvcc",
        normalized_url="example.org/mvcc",
        content_type="paper",
        source_platform="web",
    )
    fobj = FileObject(
        storage_key="blobs/mvcc.pdf",
        content_hash="abcdef0123456789abcdef0123456789",
        byte_size=4096,
        mime_type="application/pdf",
    )
    app_session.add_all([note, res, fobj])
    app_session.flush()

    att = Attachment(
        id=att_id,
        file_object_id=fobj.id,
        name="mvcc.pdf",
        original_name="mvcc.pdf",
        mime_type="application/pdf",
        size_bytes=4096,
        file_kind="pdf",
        content_hash=fobj.content_hash,
    )
    task = Task(id=task_id, title="Benchmark FTS")
    app_session.add_all([att, task])
    app_session.flush()
    app_session.add(TaskSubtask(task_id=task_id, title="Run EXPLAIN"))
    app_session.add(
        EntityRelation(
            source_id=note_id,
            source_type="note",
            target_id=res_id,
            target_type="resource",
            relation_kind="cites",
        )
    )
    app_session.flush()

    # ON DELETE RESTRICT protects referenced physical FileObject
    with pytest.raises(IntegrityError):
        with app_session.begin_nested():
            app_session.delete(fobj)
            app_session.flush()

    # Deleting Task cascades TaskSubtask
    app_session.delete(task)
    app_session.flush()
    assert app_session.scalar(select(func.count()).select_from(TaskSubtask)) == 0

    # Generated PostgreSQL FTS vector matches query
    matched_ids = app_session.scalars(
        select(Note.id).where(
            text("search_vector @@ plainto_tsquery('english', :q)").bindparams(q="concurrency")
        )
    ).all()
    assert matched_ids == [note_id]

    # Optimistic concurrency version bumps automatically via PostgreSQL trigger on UPDATE
    initial_version = note.version
    assert initial_version == 1
    note.title = "MVCC Architecture Revised"
    app_session.flush()
    app_session.refresh(note)
    assert note.version == 2


def test_transaction_scope_rollback_atomicity(
    clean_test_db: None,
    app_session_factory: sessionmaker[Session],
) -> None:
    with pytest.raises(IntegrityError):
        with transaction_scope(app_session_factory) as s:
            s.add(Tag(name="atomic-tag"))
            s.flush()
            # Trigger check violation inside same transaction
            s.add(Tag(name="INVALID UPPERCASE"))

    with app_session_factory() as verify_sess:
        assert verify_sess.scalar(select(func.count()).select_from(Tag)) == 0
