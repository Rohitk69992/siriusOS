from __future__ import annotations

from datetime import datetime
from heapq import nsmallest
from typing import Any
import uuid

from sqlalchemy import any_, delete, literal, or_, select, union_all
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import AppSecuritySettings
from app.core.exceptions import DomainConflictError, DomainValidationError, EntityNotFoundError
from app.domains.relationships import ensure_target_exists_and_active
from app.domains.shared import map_integrity_error, run_idempotent
from app.models.execution import Project, Task
from app.models.knowledge import Resource
from app.models.learning import LearningActivity, LearningTopic, LearningTrack
from app.models.library import Attachment
from app.models.notes import Note, NoteLink
from app.models.planning import Goal
from app.models.relations import EntityRelation
from app.schemas.notes_library import (
    BacklinkItemRead,
    BacklinksResponse,
    GraphEdgeRead,
    GraphNodeRead,
    KnowledgeGraphResponse,
    RelationCreateRequest,
    RelationRead,
)

RELATION_LABELS: dict[str, str] = {
    "cites": "cites",
    "documents": "documents",
    "explains": "explains",
    "linked_note": "linked note",
    "supports": "supports",
    "studies": "studies",
    "uses": "uses",
    "references": "references",
    "documented_by": "documented by",
    "learns_from": "learns from",
    "noted_in": "noted in",
    "attached_file": "attaches",
}

GRAPH_ENTITY_TYPES: tuple[str, ...] = (
    "note",
    "resource",
    "project",
    "task",
    "goal",
    "learning_topic",
    "attachment",
)


def _node_key(entity_type: str, entity_id: uuid.UUID) -> str:
    return f"{entity_type}:{entity_id}"


def _incident_ids(db: Session, roots: set[uuid.UUID], depth: int, *, incoming=False) -> set[uuid.UUID]:
    """Find candidate IDs only. Active node checks and exact traversal follow."""
    seen = set(roots)
    frontier = roots
    for _ in range(depth):
        if not frontier:
            break
        batch = list(frontier)
        discovered = set()
        for left, right in ((NoteLink.source_note_id, NoteLink.target_note_id),
                            (EntityRelation.source_id, EntityRelation.target_id)):
            predicate = right == any_(batch)
            if not incoming:
                predicate = or_(predicate, left == any_(batch))
            for src, dst in db.execute(select(left, right).where(predicate)):
                discovered.update((src, dst))
        links = (Task.project_id, Task.goal_id, Task.learning_topic_id)
        tests = [col == any_(batch) for col in links]
        if not incoming:
            tests.append(Task.id == any_(batch))
        for task, *targets in db.execute(select(Task.id, *links).where(Task.deleted_at.is_(None), or_(*tests))):
            discovered.add(task)
            if task in frontier and not incoming:
                discovered.update(x for x in targets if x)
        frontier = discovered - seen
        seen.update(frontier)
    return seen


def _browse_ids(db: Session, entity_types: list[str] | None, limit: int) -> tuple[set[uuid.UUID], int]:
    """Preserve Python Unicode ordering without hydrating the entire workspace."""
    statements = []
    for kind, model, title in (
        ("note", Note, Note.title), ("resource", Resource, Resource.title),
        ("project", Project, Project.name), ("task", Task, Task.title),
        ("goal", Goal, Goal.title), ("learning_topic", LearningTopic, LearningTopic.title),
        ("attachment", Attachment, Attachment.name),
    ):
        if entity_types and kind not in entity_types:
            continue
        stmt = select(literal(kind), model.id, title)
        if model is LearningTopic:
            stmt = stmt.join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
            model = LearningTrack
        statements.append(stmt.where(model.deleted_at.is_(None)))
    if not statements:
        return set(), 0

    total = 0

    def keys():
        nonlocal total
        for kind, uid, title in db.execute(union_all(*statements).execution_options(yield_per=512)):
            total += 1
            if kind == "note" and not title:
                title = "Untitled note"
            yield title.lower(), _node_key(kind, uid), uid

    selected = nsmallest(limit, keys())
    return {uid for _, _, uid in selected}, total


def _load_active_graph_nodes(
    db: Session, candidates: set[uuid.UUID] | None = None,
) -> tuple[dict[str, GraphNodeRead], dict[str, datetime]]:
    def active(stmt, key):
        return db.execute(stmt if candidates is None else stmt.where(key == any_(list(candidates))))

    nodes: dict[str, GraphNodeRead] = {}
    updated_map: dict[str, datetime] = {}

    for nid, title, upd in active(
        select(Note.id, Note.title, Note.updated_at).where(Note.deleted_at.is_(None)),
        Note.id,
    ):
        k = _node_key("note", nid)
        nodes[k] = GraphNodeRead(key=k, id=nid, entity_type="note", title=title or "Untitled note", subtitle="Note")
        updated_map[k] = upd

    for rid, title, plat, upd in active(
        select(Resource.id, Resource.title, Resource.source_platform, Resource.updated_at).where(Resource.deleted_at.is_(None)),
        Resource.id,
    ):
        k = _node_key("resource", rid)
        nodes[k] = GraphNodeRead(key=k, id=rid, entity_type="resource", title=title, subtitle=plat)
        updated_map[k] = upd

    for pid, name, status, upd in active(
        select(Project.id, Project.name, Project.status, Project.updated_at).where(Project.deleted_at.is_(None)),
        Project.id,
    ):
        k = _node_key("project", pid)
        nodes[k] = GraphNodeRead(key=k, id=pid, entity_type="project", title=name, subtitle=status)
        updated_map[k] = upd

    for tid, title, status, upd in active(
        select(Task.id, Task.title, Task.status, Task.updated_at).where(Task.deleted_at.is_(None)),
        Task.id,
    ):
        k = _node_key("task", tid)
        nodes[k] = GraphNodeRead(key=k, id=tid, entity_type="task", title=title, subtitle=status)
        updated_map[k] = upd

    for gid, title, horizon, upd in active(
        select(Goal.id, Goal.title, Goal.horizon, Goal.updated_at).where(Goal.deleted_at.is_(None)),
        Goal.id,
    ):
        k = _node_key("goal", gid)
        nodes[k] = GraphNodeRead(key=k, id=gid, entity_type="goal", title=title, subtitle=horizon)
        updated_map[k] = upd

    for top_id, title, comp, upd in active(
        select(LearningTopic.id, LearningTopic.title, LearningTopic.competency_level, LearningTopic.updated_at)
        .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
        .where(LearningTrack.deleted_at.is_(None)),
        LearningTopic.id,
    ):
        k = _node_key("learning_topic", top_id)
        nodes[k] = GraphNodeRead(
            key=k,
            id=top_id,
            entity_type="learning_topic",
            title=title,
            subtitle=f"Level {comp}",
        )
        updated_map[k] = upd

    for att_id, name, kind, upd in active(
        select(Attachment.id, Attachment.name, Attachment.file_kind, Attachment.updated_at).where(
            Attachment.deleted_at.is_(None)
        ),
        Attachment.id,
    ):
        k = _node_key("attachment", att_id)
        nodes[k] = GraphNodeRead(
            key=k,
            id=att_id,
            entity_type="attachment",
            title=name,
            subtitle=kind.upper(),
        )
        updated_map[k] = upd
    return nodes, updated_map


def _collect_all_active_edges(db: Session, nodes: dict[str, GraphNodeRead]) -> list[GraphEdgeRead]:
    edges: list[GraphEdgeRead] = []
    seen: set[tuple[str, str, str]] = set()

    def _add(
        *,
        edge_id: uuid.UUID | None,
        src_type: str,
        src_id: uuid.UUID,
        tgt_type: str,
        tgt_id: uuid.UUID,
        kind: str,
        label: str,
        deletable: bool,
    ) -> None:
        sk = _node_key(src_type, src_id)
        tk = _node_key(tgt_type, tgt_id)
        if sk == tk or sk not in nodes or tk not in nodes:
            return
        dedup_key = (sk, tk, label)
        if dedup_key in seen:
            return
        seen.add(dedup_key)
        edges.append(
            GraphEdgeRead(
                id=edge_id,
                source_key=sk,
                target_key=tk,
                source_id=src_id,
                source_type=src_type,  # type: ignore[arg-type]
                target_id=tgt_id,
                target_type=tgt_type,  # type: ignore[arg-type]
                relation_kind=kind,
                label=label,
                deletable=deletable,
            )
        )

    ids = [node.id for node in nodes.values()]
    if not ids:
        return []
    note_links = select(NoteLink.source_note_id, NoteLink.target_note_id).where(
        NoteLink.source_note_id == any_(ids), NoteLink.target_note_id == any_(ids))
    for src_id, tgt_id in db.execute(note_links):
        _add(
            edge_id=None,
            src_type="note",
            src_id=src_id,
            tgt_type="note",
            tgt_id=tgt_id,
            kind="linked_note",
            label="references",
            deletable=True,
        )

    relations = select(EntityRelation).where(
        EntityRelation.source_id == any_(ids), EntityRelation.target_id == any_(ids))
    for rel in db.scalars(relations):
        _add(
            edge_id=rel.id,
            src_type=rel.source_type,
            src_id=rel.source_id,
            tgt_type=rel.target_type,
            tgt_id=rel.target_id,
            kind=rel.relation_kind,
            label=RELATION_LABELS.get(rel.relation_kind, rel.relation_kind),
            deletable=True,
        )

    # Derived structural edges from task FKs
    for t_id, proj_id, goal_id, topic_id in db.execute(
        select(Task.id, Task.project_id, Task.goal_id, Task.learning_topic_id).where(Task.deleted_at.is_(None), Task.id == any_(ids))
    ).all():
        if proj_id is not None:
            _add(edge_id=None, src_type="task", src_id=t_id, tgt_type="project", tgt_id=proj_id, kind="belongs_to", label="belongs to", deletable=False)
        if goal_id is not None:
            _add(edge_id=None, src_type="task", src_id=t_id, tgt_type="goal", tgt_id=goal_id, kind="advances", label="advances", deletable=False)
        if topic_id is not None:
            _add(edge_id=None, src_type="task", src_id=t_id, tgt_type="learning_topic", tgt_id=topic_id, kind="practices", label="practices", deletable=False)

    return edges


def get_knowledge_graph(
    db: Session,
    *,
    entity_types: list[str] | None = None,
    focus_entity_type: str | None = None,
    focus_entity_id: uuid.UUID | None = None,
    depth: int = 1,
    search: str | None = None,
    limit: int = 250,
) -> KnowledgeGraphResponse:
    candidates = None
    browse_count = None
    if focus_entity_type and focus_entity_id:
        candidates = _incident_ids(db, {focus_entity_id}, max(1, min(depth, 3)))
    elif not (search and search.strip()):
        candidates, browse_count = _browse_ids(db, entity_types, limit)
    all_nodes, _updated_map = _load_active_graph_nodes(db, candidates)
    # Unfocused browsing needs edges only for nodes on the selected page.
    needs_edges = browse_count is None
    all_edges = _collect_all_active_edges(db, all_nodes) if needs_edges else []

    allowed_keys = set(all_nodes.keys())
    if entity_types:
        et_set = set(entity_types)
        allowed_keys = {k for k, n in all_nodes.items() if n.entity_type in et_set}

    if focus_entity_type and focus_entity_id:
        fk = _node_key(focus_entity_type, focus_entity_id)
        if fk not in all_nodes:
            raise EntityNotFoundError("Focus entity does not exist in active graph.")
        adj: dict[str, set[str]] = {}
        for e in all_edges:
            adj.setdefault(e.source_key, set()).add(e.target_key)
            adj.setdefault(e.target_key, set()).add(e.source_key)
        visited: set[str] = {fk}
        frontier: set[str] = {fk}
        bounded_depth = max(1, min(3, depth))
        for _ in range(bounded_depth):
            nxt: set[str] = set()
            for cur in frontier:
                for nb in adj.get(cur, set()):
                    if nb not in visited:
                        visited.add(nb)
                        nxt.add(nb)
            frontier = nxt
        allowed_keys &= visited

    if search and search.strip():
        toks = [t.lower() for t in search.strip().split() if t]
        matched = {
            k for k in allowed_keys
            if all(t in all_nodes[k].title.lower() or t in (all_nodes[k].subtitle or "").lower() for t in toks)
        }
        expanded = set(matched)
        for e in all_edges:
            if e.source_key in matched and e.target_key in allowed_keys:
                expanded.add(e.target_key)
            if e.target_key in matched and e.source_key in allowed_keys:
                expanded.add(e.source_key)
        allowed_keys = expanded

    sorted_keys = sorted(allowed_keys, key=lambda k: (all_nodes[k].title.lower(), k))
    total = len(sorted_keys) if browse_count is None else browse_count
    truncated = total > limit
    selected_keys = set(sorted_keys[:limit])

    if needs_edges:
        final_edges = [e for e in all_edges if e.source_key in selected_keys and e.target_key in selected_keys]
    else:
        final_edges = _collect_all_active_edges(db, {k: all_nodes[k] for k in selected_keys})
    degree_counts: dict[str, int] = {k: 0 for k in selected_keys}
    for e in final_edges:
        degree_counts[e.source_key] = degree_counts.get(e.source_key, 0) + 1
        degree_counts[e.target_key] = degree_counts.get(e.target_key, 0) + 1

    final_nodes = [
        GraphNodeRead(
            key=all_nodes[k].key,
            id=all_nodes[k].id,
            entity_type=all_nodes[k].entity_type,
            title=all_nodes[k].title,
            subtitle=all_nodes[k].subtitle,
            degree=degree_counts.get(k, 0),
        )
        for k in sorted(selected_keys, key=lambda item: (-degree_counts.get(item, 0), all_nodes[item].title.lower(), item))
    ]
    return KnowledgeGraphResponse(
        nodes=final_nodes,
        edges=final_edges,
        total_nodes=total,
        total_edges=len(final_edges),
        truncated=truncated,
    )


def get_backlinks_for_entity(
    db: Session,
    *,
    target_type: str,
    target_id: uuid.UUID,
) -> BacklinksResponse:
    ensure_target_exists_and_active(db, entity_id=target_id, expected_type=target_type)
    candidates = _incident_ids(db, {target_id}, 1, incoming=True)
    all_nodes, updated_map = _load_active_graph_nodes(db, candidates)
    all_edges = _collect_all_active_edges(db, all_nodes)
    tk = _node_key(target_type, target_id)

    items: list[BacklinkItemRead] = []
    for e in all_edges:
        if e.target_key == tk:
            src_node = all_nodes.get(e.source_key)
            if src_node:
                items.append(
                    BacklinkItemRead(
                        relation_id=e.id,
                        source_id=src_node.id,
                        source_type=src_node.entity_type,
                        source_title=src_node.title,
                        relation_label=e.label,
                        updated_at=updated_map.get(src_node.key),
                    )
                )

    # Also include LearningActivity resource/note references pointing to target
    if target_type in {"resource", "note"}:
        fk_col = LearningActivity.resource_id if target_type == "resource" else LearningActivity.note_id
        act_rows = db.execute(
            select(LearningActivity.topic_id, LearningTopic.title)
            .join(LearningTopic, LearningTopic.id == LearningActivity.topic_id)
            .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
            .where(fk_col == target_id, LearningTrack.deleted_at.is_(None))
        ).all()
        existing_pairs = {(it.source_type, it.source_id, it.relation_label) for it in items}
        for top_id, top_title in act_rows:
            if ("learning_topic", top_id, "studies via activity") not in existing_pairs:
                items.append(
                    BacklinkItemRead(
                        relation_id=None,
                        source_id=top_id,
                        source_type="learning_topic",
                        source_title=top_title,
                        relation_label="studies via activity",
                    )
                )

    items.sort(key=lambda item: (item.source_title.lower(), item.relation_label))
    return BacklinksResponse(
        target_id=target_id,
        target_type=target_type,  # type: ignore[arg-type]
        items=items,
    )


def create_relation_edge(
    db: Session,
    payload: RelationCreateRequest,
    *,
    idempotency_key: str | None = None,
    settings: AppSecuritySettings,
) -> tuple[dict[str, Any], int, bool]:
    def _work(tx: Session) -> tuple[dict[str, Any], int]:
        if payload.source_id == payload.target_id and payload.source_type == payload.target_type:
            raise DomainValidationError("Self-referencing relationships are prohibited.")
        ensure_target_exists_and_active(tx, entity_id=payload.source_id, expected_type=payload.source_type)
        ensure_target_exists_and_active(tx, entity_id=payload.target_id, expected_type=payload.target_type)

        if payload.source_type == "note" and payload.target_type == "note" and payload.relation_kind == "linked_note":
            existing_nl = tx.scalar(
                select(NoteLink).where(
                    NoteLink.source_note_id == payload.source_id,
                    NoteLink.target_note_id == payload.target_id,
                )
            )
            if existing_nl is not None:
                raise DomainConflictError("Wiki-link between these notes already exists.")
            tx.add(NoteLink(source_note_id=payload.source_id, target_note_id=payload.target_id))
            tx.flush()
            res = RelationRead(
                id=None,
                source_id=payload.source_id,
                source_type="note",
                target_id=payload.target_id,
                target_type="note",
                relation_kind="linked_note",
                created_at=datetime.now().astimezone(),
            )
            return res.model_dump(mode="json", by_alias=True), 201

        rel = EntityRelation(
            source_id=payload.source_id,
            source_type=payload.source_type,
            target_id=payload.target_id,
            target_type=payload.target_type,
            relation_kind=payload.relation_kind,
        )
        try:
            tx.add(rel)
            tx.flush()
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc
        tx.refresh(rel)
        res = RelationRead(
            id=rel.id,
            source_id=rel.source_id,
            source_type=rel.source_type,  # type: ignore[arg-type]
            target_id=rel.target_id,
            target_type=rel.target_type,  # type: ignore[arg-type]
            relation_kind=rel.relation_kind,
            created_at=rel.created_at,
        )
        return res.model_dump(mode="json", by_alias=True), 201

    return run_idempotent(
        db,
        scope_key="POST:/api/v1/graph/relations",
        idempotency_key=idempotency_key,
        payload=payload.model_dump(mode="json"),
        settings=settings,
        work_fn=_work,
    )


def delete_relation_edge(db: Session, relation_id: uuid.UUID) -> None:
    res = db.execute(delete(EntityRelation).where(EntityRelation.id == relation_id))
    if (res.rowcount or 0) == 0:
        raise EntityNotFoundError("Relationship edge not found.")


def delete_note_wiki_link(db: Session, *, source_note_id: uuid.UUID, target_note_id: uuid.UUID) -> None:
    res = db.execute(
        delete(NoteLink).where(
            NoteLink.source_note_id == source_note_id,
            NoteLink.target_note_id == target_note_id,
        )
    )
    if (res.rowcount or 0) == 0:
        raise EntityNotFoundError("Note link not found.")
