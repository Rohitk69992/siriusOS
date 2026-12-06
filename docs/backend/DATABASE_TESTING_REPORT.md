# SiriusOS — PostgreSQL Database Testing & Verification Report (Phase 2.1)

All backend database checks executed against a live self-managed **PostgreSQL 18.4** cluster (`127.0.0.1:5436`, database `siriusos_test`), strictly isolated from `dev` (`127.0.0.1:5435`, database `siriusos`) and pre-existing system services (`5432`, `5433`).

---

## 1. Execution Summary

| Verification Suite | Scope / Target | Outcome | Exact Metrics |
|---|---|---|---|
| `backend\.venv\Scripts\python.exe -m pytest tests -v` | `backend/tests/` (`siriusos_test`, `127.0.0.1:5436`) | **PASSED** | **18 passed, 0 failed, 0 skipped** (`14.38s`, 0 warnings) |
| `.venv\Scripts\alembic.exe -x target=test` lifecycle | `downgrade base -> upgrade head -> check -> upgrade head -> downgrade base -> upgrade head -> check` | **PASSED** | Exit code `0`; `"No new upgrade operations detected."` |
| `.venv\Scripts\alembic.exe -x target=dev check` | `siriusos` (`127.0.0.1:5435`) | **PASSED** | Revision `0001`; 0 model drift |
| `python -m app.cli.db_admin --target dev verify-empty` | All 52 physical domain tables in `public` | **PASSED** | `"checked_tables": 52`, `"is_empty": true` (`0` rows) |
| `python -m app.cli.db_admin --target test verify-empty` | All 52 physical domain tables in `siriusos_test` | **PASSED** | `"checked_tables": 52`, `"is_empty": true` (`0` rows) |
| `npm run typecheck; npm test` | Existing React / TypeScript frontend regression suite | **PASSED** | `tsc -b` exit code `0`; **11 test files, 40 passed** (`15.74s`) |

---

## 2. Backend Integration Test Cases Verified (`18 / 18 Passed`)

### Connection, Security & Privilege Isolation (`tests/test_connection.py`)
1. `test_migrator_health_check`: Confirmed live PostgreSQL 18.4 UTC connectivity as `siriusos_migrator`.
2. `test_app_role_health_check`: Confirmed live connectivity as least-privilege `siriusos_app`.
3. `test_safe_summary_and_error_masking_never_leak_secrets`: Confirmed `ResolvedDbTarget.safe_summary()` and `verify_database_health()` error outputs mask credentials cleanly.
4. `test_app_role_cannot_execute_ddl_privileges`: Confirmed `siriusos_app` is blocked from `CREATE TABLE` and `DROP TABLE alembic_version`.

### Schema Parity & PostgreSQL Triggers (`tests/test_schema_and_migrations.py`)
5. `test_all_52_tables_and_alembic_revision_exist`: Verified all 52 SQLAlchemy domain tables + `alembic_version = '0001'` in `public`.
6. `test_zero_alembic_model_drift`: Verified programmatic `compare_metadata` equals `[]`.
7. `test_plpgsql_functions_and_triggers_installed`: Verified all 5 `sirius_*` functions and representative triggers in `pg_proc` and `pg_trigger`.
8. `test_notes_fts_gin_index_and_partial_url_unique_index`: Verified GIN index `ix_notes_search_vector_gin` and partial unique index `uq_resources_active_normalized_url`.

### Integrity, Constraints, Triggers, FTS & Transactions (`tests/test_integrity_and_constraints.py`)
9. `test_single_owner_and_single_preferences_enforced`: Confirmed inserting a 2nd `Owner` or 2nd `WorkspacePreferences` raises `IntegrityError`.
10. `test_canonical_tag_normalization_and_uniqueness`: Confirmed uppercase, untrimmed, blank, and duplicate tag names raise `IntegrityError`.
11. `test_resource_url_dedup_active_only_and_scheme_check`: Confirmed active duplicate `normalized_url` and `javascript:` URLs fail, while soft-deleting (`deleted_at`) allows re-capturing the URL.
12. `test_hierarchy_cycle_prevention_on_collections_notes_and_goals`: Confirmed 3-node cycles on `collections`, `notes`, and `goals` are blocked by `sirius_prevent_hierarchy_cycle`.
13. `test_dag_cycle_prevention_on_tasks_and_learning_tracks`: Confirmed 3-node `task_dependencies` cycles and `learning_track_prerequisites` cycles are blocked by `sirius_prevent_dag_cycle`.
14. `test_custom_database_template_keys_cross_db_isolation_and_cell_type_trigger`: Confirmed string keys (`p-title`, `v-table`), cross-DB composite FK isolation, URL validation, relation target validation, and slot matching via `sirius_validate_custom_db_cell_value`.
15. `test_cross_module_relations_restrict_delete_fts_and_version_bump`: Confirmed `entity_relations` composite registry FK, `ON DELETE RESTRICT` protecting `file_objects`, `ON DELETE CASCADE` on `task_subtasks`, real PostgreSQL `TSVECTOR` FTS (`@@ plainto_tsquery`), and automatic `version` bump (`1 -> 2`) on `UPDATE`.
16. `test_transaction_scope_rollback_atomicity`: Confirmed `transaction_scope` rolls back prior statements cleanly on mid-transaction failure.

### Empty Initialization & Crash-Safe Durability (`tests/test_persistence_and_empty.py`)
17. `test_all_52_domain_tables_initialize_completely_empty`: Confirmed `0` rows across all 52 domain tables prior to user input.
18. `test_real_postgresql_restart_persistence`: Committed `Owner`, `WorkspacePreferences`, `Collection`, `Resource`, `Note` (updated to `version = 2` + FTS), and `CustomDatabase` cell data, executed a real Windows PostgreSQL daemon restart (`manage_local_pg.ps1 -Action restart -Mode test`), reconnected from a fresh engine pool, and confirmed all records and FTS results persisted intact before automated cleanup restored `siriusos_test` to empty.
