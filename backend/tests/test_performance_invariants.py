"""Result invariants and SQL budgets, independent of machine speed."""
from sqlalchemy import event, select

from app.database.base import Base
from app.domains.database_service import list_database_records
from app.domains.graph_service import get_knowledge_graph
from app.domains.insights_service import get_analytics_overview, get_dashboard_summary
from app.domains.learning_service import get_revision_queue
from tests.performance_profile import seed, uid


def test_paged_results_and_query_budgets(clean_test_db, app_engine, app_session_factory):
    with app_engine.begin() as conn:
        dbid = seed(conn, 100)
    statements = []

    def observe(conn, cursor, statement, parameters, context, many):
        statements.append(statement)

    with app_session_factory() as db:
        event.listen(db.connection(), "before_cursor_execute", observe)
        page, total = list_database_records(db, database_id=dbid, offset=10, limit=3)
        assert total == 201 and [r.id for r in page] == [uid(8,i) for i in (9,10,11)]
        assert len(statements) <= 5
        assert any("FROM custom_database_records" in sql and "LIMIT" in sql for sql in statements)
        page, total = list_database_records(db, database_id=dbid, search=" TRUE ", limit=2, offset=1)
        assert total == 133 and [r.id for r in page] == [uid(8,2), uid(8,4)]
        page, total = list_database_records(db, database_id=dbid, sort_by="p-check", limit=2)
        assert total == 201 and all(not r.values["p-check"] for r in page)
        assert list_database_records(db, database_id=dbid, offset=201) == ([], 201)
        statements.clear()
        queue = get_revision_queue(db, filter_mode="difficult", offset=3, limit=2)
        assert queue.total_count == 101 and len(queue.items) == 2 and queue.has_more
        assert all(item.is_difficult for item in queue.items)
        assert len(statements) <= 8
        tail = get_revision_queue(db, filter_mode="all", offset=101)
        assert not tail.has_more and not tail.items and tail.total_count == 101
        dashboard = get_dashboard_summary(db)
        analytics = get_analytics_overview(db)
        tasks = Base.metadata.tables["tasks"]
        statuses = db.scalars(select(tasks.c.status).where(tasks.c.deleted_at.is_(None),
                                                         tasks.c.archived_at.is_(None))).all()
        assert dashboard.counts.open_tasks_count == sum(s != "done" for s in statuses)
        assert dashboard.counts.active_projects_count == 11 and len(dashboard.active_projects) == 4
        assert analytics.resources_total == 196
        assert sum(group.count for group in analytics.platform_data) == analytics.resources_total
        assert analytics.learning_tracks[0].total_topics == 101


def test_graph_pruning_matches_complete_graph(clean_test_db, app_engine, app_session_factory):
    with app_engine.begin() as conn:
        seed(conn, 50)
    with app_session_factory() as db:
        full = get_knowledge_graph(db, limit=500)
        assert not full.truncated
        first = get_knowledge_graph(db, limit=7)
        wanted = sorted(full.nodes, key=lambda node: (node.title.lower(), node.key))[:7]
        assert {n.key for n in first.nodes} == {n.key for n in wanted}
        assert first.total_nodes == full.total_nodes and first.truncated
        for kind in ("project", "note", "learning_topic"):
            root = next(n for n in full.nodes if n.entity_type == kind and n.degree)
            seen = {root.key}
            for depth in (1, 2, 3):
                seen |= {key for e in full.edges if e.source_key in seen or e.target_key in seen
                         for key in (e.source_key, e.target_key)}
                focused = get_knowledge_graph(db, focus_entity_type=kind, focus_entity_id=root.id,
                                              depth=depth, limit=500)
                assert {n.key for n in focused.nodes} == seen
                assert focused.total_edges == sum(e.source_key in seen and e.target_key in seen for e in full.edges)
