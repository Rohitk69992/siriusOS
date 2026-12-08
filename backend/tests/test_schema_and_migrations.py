from __future__ import annotations

from pathlib import Path

from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, inspect, text

from app.database.base import Base
import app.models  # noqa: F401


def test_all_54_tables_and_alembic_revision_exist(migrator_engine: Engine) -> None:
    inspector = inspect(migrator_engine)
    db_tables = set(inspector.get_table_names(schema="public"))
    expected_tables = set(Base.metadata.tables.keys())

    assert len(expected_tables) == 57
    assert expected_tables.issubset(db_tables)
    assert "alembic_version" in db_tables

    with migrator_engine.connect() as conn:
        rev = conn.execute(text("SELECT version_num FROM public.alembic_version")).scalar_one()
    assert rev == "0006"


def test_zero_alembic_model_drift(migrator_engine: Engine) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    script = ScriptDirectory.from_config(alembic_cfg)
    assert script.get_current_head() == "0006"

    with migrator_engine.connect() as conn:
        mc = MigrationContext.configure(
            conn,
            opts={"compare_type": True, "compare_server_default": True},
        )
        diffs = compare_metadata(mc, Base.metadata)
    assert diffs == []


def test_plpgsql_functions_and_triggers_installed(migrator_engine: Engine) -> None:
    expected_functions = {
        "sirius_set_updated_at",
        "sirius_set_updated_at_and_version",
        "sirius_prevent_hierarchy_cycle",
        "sirius_prevent_dag_cycle",
        "sirius_validate_custom_db_cell_value",
    }
    expected_triggers = {
        "trg_collections_no_cycle",
        "trg_notes_no_cycle",
        "trg_goals_no_cycle",
        "trg_task_dependencies_no_cycle",
        "trg_learning_track_prerequisites_no_cycle",
        "trg_custom_db_cell_value_check",
        "trg_notes_touch",
        "trg_tasks_touch",
        "trg_workspace_preferences_touch",
        "trg_auth_rate_limit_buckets_updated_at",
    }

    with migrator_engine.connect() as conn:
        funcs = set(
            conn.execute(
                text(
                    "SELECT p.proname FROM pg_proc p "
                    "JOIN pg_namespace n ON n.oid = p.pronamespace "
                    "WHERE n.nspname = 'public' AND p.proname LIKE 'sirius_%'"
                )
            ).scalars()
        )
        triggers = set(
            conn.execute(
                text(
                    "SELECT tgname FROM pg_trigger "
                    "WHERE NOT tgisinternal AND tgname LIKE 'trg_%'"
                )
            ).scalars()
        )

    assert expected_functions.issubset(funcs)
    assert expected_triggers.issubset(triggers)


def test_notes_fts_gin_index_and_partial_url_unique_index(migrator_engine: Engine) -> None:
    inspector = inspect(migrator_engine)
    note_indexes = {ix["name"]: ix for ix in inspector.get_indexes("notes", schema="public")}
    assert "ix_notes_search_vector_gin" in note_indexes
    assert note_indexes["ix_notes_search_vector_gin"].get("dialect_options", {}).get("postgresql_using") == "gin"

    resource_indexes = {ix["name"]: ix for ix in inspector.get_indexes("resources", schema="public")}
    assert "uq_resources_active_normalized_url" in resource_indexes
    assert resource_indexes["uq_resources_active_normalized_url"]["unique"] is True
