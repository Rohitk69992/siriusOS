# Migration test evidence

## Verification environment

December 13, 2026 on `phase2-backend`, based on baseline commit `57feaed` (prior commit `d22ddaa`), `14` modified tracked files in the working tree. Synthetic IndexedDB, temporary private filesystem roots, throwaway PG18 clusters, and isolated `siriusos_test` only. Development on `127.0.0.1:5435` was untouched and left offline (last observed revision `0004`). The test database on `127.0.0.1:5436` reported `0006 (head)` with no model drift (`alembic -x target=test check`). No historical Alembic migration changed.

From the repository root, use exclusive test-cluster access and run the following commands:

```powershell
npm run typecheck
npm run build
npm test
npm audit --json
.\backend\.venv\Scripts\python.exe scripts/generate_storage_types.py --check
.\backend\.venv\Scripts\python.exe scripts/test_security_gate.py
uvx pip-audit --path backend/.venv/Lib/site-packages --progress-spinner off
uvx bandit -q -r backend/app -f json
$env:SIRIUSOS_USE_TEST_DB = '1'
$env:RUN_STORAGE_BROWSER = '1'
$env:RUN_STORAGE_RESOURCES = '1'
$env:RUN_STORAGE_BENCH = '1'
$env:RUN_WORKSPACE_E2E = '1'
$env:RUN_MIGRATION_LARGE = '1'
Set-Location backend
& .\.venv\Scripts\python.exe -m alembic -x target=test current
& .\.venv\Scripts\python.exe -m alembic -x target=test check
& .\.venv\Scripts\python.exe tests/migration_rehearsal.py
& .\.venv\Scripts\python.exe -m pytest -q -s --tb=short
& .\.venv\Scripts\python.exe -m pytest -q --tb=short tests/migration_live_recovery.py
Set-Location ..
git diff --check
powershell -ExecutionPolicy Bypass -File C:\SiriusOS\scripts\verify_repo_security.ps1
```

TypeScript (`tsc -b`), Vite production build (`3281` modules transformed), `generate_storage_types.py --check`, and `test_security_gate.py` (`18` scanner regression cases) all passed cleanly. Vitest passed `52` tests across `15` files (`14.35s`). `npm audit --json` reported `0` vulnerabilities across all severities (`exit 0`). `pip-audit` reported `No known vulnerabilities found` (`exit 0`) and skipped `2` local unpublished packages (`siriusos-backend 0.2.0`, `siriusos-database 0.1.0`).

## Scope of the migration probes

- **Chromium IndexedDB & archive recovery**: Chromium saves fixtures through IndexedDB (`tests/migration-source.mjs`), creates two logical attachments backed by one physical PDF, detects a source preference change, restores the original preference, and verifies fresh empty-profile recovery (`tests/migration-recovery.mjs`).
- **Historical schemas, `undefined.json`, Tiptap math, & typed database cells**: Permanent unit and Chromium round-trip tests (`tests/test_migration_archive.py`, `tests/test_migration_source.py`) verify empty schema `0` and `1` snapshots, omitted/`undefined` `pinnedItemRefs`, `reviewReflections`, and `WorkspacePreferences` optional fields across versions `0..2`, `reducedMotion -> motion_preference` fallback, `blobs.json` MIME fallback, `@tiptap/extension-mathematics` inline/block math and MathML/taskList/details HTML preserving literal apostrophes (`f'(x)`) without `&#x27;` escaping, verbatim safe URL preservation, optional `relationTarget` (`notes`, `resources`, `tasks`, `projects`, or multi-target entity lookup), blank `""` cleared cells across all `11` `CustomDatabase` property types, and rejection of string-encoded numeric values.
- **Independent decoupled reconciliation**: `tests/test_migration_source.py::test_independent_reconciler_isolation_and_omission_detection` AST-verifies that `app.domains.migration_reconcile` imports none of `migration_source`, `migration_graph`, `migration_validation`, or `database_service`, and verifies discrepancy detection (`errors` + `ArchiveError`) when rows or fields are dropped or corrupted across `entity_relations`, `pinned_items`, `review_reflections`, `note_revisions`, `learning_practice_questions`, `learning_revision_attempts`, `workspace_preferences.motion_preference`, typed cell slots (`value_boolean`, `value_number`, `value_relation_entity_id`), physical bytes, and unrecognized archive keys.
- **Authenticated HTTP API, worker crashes, & coordinator locks**: FastAPI `TestClient` tests exercise ZIP preview and execution routes with auth/CSRF/stale-plan enforcement (`test_phase231_hardening.py`, `test_migration_source.py`), Uvicorn + PostgreSQL restart recovery (`tests/migration_restart.py`), subprocess `os._exit(73)` crash recovery across all 6 stages (`before`, `ingest`, `published`, `structured`, `relationship`, `reconcile`), cross-connection coordinator locking, and rollback after editing/removing synthetic state.
- **Development-equivalent PG18 rehearsal (`tests/migration_rehearsal.py`)**: Exercises a throwaway PostgreSQL 18 cluster with (1) populated `0001 -> 0004` (`owners`, `owner_sessions`, `attachments`) `pg_dump`/`pg_restore` and DDL collision rollback at `0006`; plus (2) a dedicated `dev_equiv_0004` database upgraded `0001 -> 0004`, populated with `owners`, `owner_sessions`, `owner_bootstrap_tokens`, and `api_idempotency_keys` (empty workspace), pre-upgrade `pg_dump`/`pg_restore`, `0004 -> 0005 -> 0006` upgrade + `alembic check`, live Chromium archive export (with Tiptap math, all-day calendar event, and 11-property `CustomDatabase` records), `prepare_objects` + `persist_new_workspace` + independent `reconcile`, FastAPI `TestClient` unlock using the pre-existing `0004` owner password (triggering Argon2 parameter rehash) and HTTP API readback (`/api/v1/notes/{id}`, `/api/v1/preferences`, `/api/v1/databases/{id}`, `/api/v1/attachments/{id}/content`), occupied-workspace import refusal on both `dev_equiv_0004` and populated `postgres`, and post-migration `0006` `pg_dump`/`pg_restore` verification confirming `differences == []`. All three stages printed `PASS` (`exit 0`).
- **Standalone CLI rehearsal (`siriusos_test`, port `5436`)**: Verified against an empty `siriusos_test` cluster using a temporary Chromium archive and private vault outside the repo: `migration_archive` (`3` records, `2` logical files, `1` physical file), `migration_inventory` (`mappingBlocked=false`, `logicalBytes=1724`, `uniqueBytes=862`), `migration_rehearsal --preview`, `--approval` (`imported`), `--rollback-isolated-run` (`rolled back; physical files retained for review`), and confirmed all 45 workspace tables returned empty (`0` rows).

## Additional live recovery evidence

With `RUN_STORAGE_BROWSER=1` and `SIRIUSOS_USE_TEST_DB=1`, the standalone live-recovery suite passed cleanly against `siriusos_test`:

```powershell
& .\.venv\Scripts\python.exe -m pytest -q --tb=short tests/migration_live_recovery.py
```

Final closure result: **`7 passed in 51.73s`**, exercising legacy schema `0` and `1` relational readback, live PostgreSQL restart and Uvicorn termination mid-insert, concurrent import rejection while preparing, rollback preservation, insufficient staging-budget rejection, and archive security validation (path traversal, compressed entries, symlinks, oversized structured entries).

## Measurements and static analysis

During the final full `RUN_MIGRATION_LARGE=1` backend suite (`102 passed`), the two `48 MiB` browser-to-PostgreSQL runs (`50,344,505`-byte archive, `50,332,521`-byte unique PDF object shared by two logical attachments) measured:

| Scenario | Browser export ms | ZIP validation ms | Repeated object preparation ms |
|---|---:|---:|---:|
| Confirmed HTTP import | 596 | 117 | 612 |
| Lost response and retry | 636 | 114 | 796 |

Prior single-sample `d22ddaa` preview/execution timing (`535`/`542 ms` preview, `1740`/`6762 ms` execution interval including stale-plan/preview probes) and sampled parent working set (`493,662,208` bytes) remain in Git history (`d22ddaa`) and `.local/engineering/phase-2-5-migration-checkpoint.md`.

Bandit (`uvx bandit -q -r backend/app -f json`) scanned `25,664` LOC (`nosec=0`, `skipped_tests=0`) and exited `1` with the exact same `3` reviewed medium findings (`0` new findings across all Phase 2.5 additions): `B104` at `backend/app/core/config.py` lines `344` and `348` (explicit production rejection of wildcard origin/host bindings) and `B608` at `backend/app/cli/migration_rehearsal.py` line `47` (workspace fingerprint built solely from the fixed internal `WORKSPACE` table allowlist and SQLAlchemy model primary keys).

## Final regression and repository checks

- **Backend full pytest suite (`RUN_*=1` all enabled)**: **`102 passed, 1 warning in 591.16s (0:09:51)`** (zero failures, zero skips; single deprecation warning from FastAPI `TestClient` importing `httpx`). Nested Playwright Chromium E2E (`tests/e2e/siriusos.spec.ts`) passed **`14 passed (2.0m)`**.
- **Supplemental live recovery**: **`7 passed in 51.73s`**.
- **Frontend verification**: `npm run typecheck` passed, `npm run build` (`3281` modules) passed, `npm test` (`15` files, `52` tests) passed, `npm audit --json` reported `0` vulnerabilities.
- **Repository security gate (`scripts/verify_repo_security.ps1`)**: `git diff --check` clean; `0` ignored files in Git index; all `25` sensitive path classes ignored; all `11` legitimate asset paths trackable; Gitleaks `v8.30.1` scanned `16` reachable commits across `7` refs and `HEAD`, Git index blobs, working/untracked candidates, and production build artifacts cleanly with `0` leaks.

## Final targeted corrections verification (post-e16afe0)

Following commit `e16afe0`, backend Python code and Alembic migrations were not altered; the `102` backend tests, `7` supplemental live-recovery tests, `14` Playwright Chromium E2E tests, and `0006` clean `alembic check` above remain preserved as historical evidence for the unchanged backend implementation. The following checks ran after the targeted fixes in `StorageAndDataPage.tsx`, `components.test.tsx`, `backend/.dockerignore`, and the closure documentation:

| Requirement | Implementation | Verification | Result |
|---|---|---|---|
| React Hook-order fix | Moved `exportFingerprint`, `migrationOrigin`, `exportingMigration` `useState` calls before `if (!snapshot) return null` in `src/features/storage/StorageAndDataPage.tsx` | `npx vitest run src/components/__tests__/components.test.tsx` (`unavailable -> available -> export -> unavailable -> available`, `console.error` spy) | **PASS** (`9 passed` in `8.03s`, targeted test `872ms`) |
| Complete frontend suite & types | Frontend workspace and test suite | `npm run typecheck`, `npm test` (`15` files), `npm run build` (`3281` modules) | **PASS** (`typecheck` exit `0`, `53 passed` in `12.72s`, Vite build clean) |
| Backend Docker exclusions | Added root + nested `siriusos-migration-*.zip`, `siriusos-backup-*.zip`, `migration-private/` to `backend/.dockerignore` | Synthetic context simulation (`12` excluded / `6` preserved) & `git check-ignore --no-index`; live `docker build` not executed (`docker` CLI absent) | **PASS (static + Git)** (`12/12` sensitive excluded, `6/6` core preserved) |
| Security & Git hygiene gate | `.gitignore`, `.dockerignore`, `backend/.dockerignore`, `.gitleaks.toml`, `scan_public_tree.py`, `verify_repo_security.ps1` | `python scripts/test_security_gate.py` (`18` cases), `git diff --check`, post-doc `scripts/verify_repo_security.ps1` | **PASS** (`0` ignored tracked files, `25` ignored classes, `11` allowed, Gitleaks history/index/tree/`dist/` `0` leaks) |
