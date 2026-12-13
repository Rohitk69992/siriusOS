# Phase 2.5 migration engineering review

## Scope and decision

December 13, 2026. Micro-closure resumed on `phase2-backend` at reviewed baseline commit `e16afe0`. IndexedDB remains authoritative in the frontend (`src/storage`). No provider cutover, personal IndexedDB import, credential change, actual development database (`127.0.0.1:5435`) upgrade, commit, or push took place. Alembic head and the isolated test cluster (`127.0.0.1:5436`, `siriusos_test`) remain at revision `0006`. Development on port `5435` was left untouched and offline (last observed revision `0004`).

Explicit operational and capacity scope for Phase 2.5 closure:
- **The migration engine is implemented and verified for isolated environments** (`siriusos_test` on port `5436` as `siriusos_app`, plus isolated throwaway PostgreSQL 18 clusters).
- **The CLI and migration API deliberately remain test-target restricted**: `check_target` and `main` in `backend/app/cli/migration_rehearsal.py` enforce `(127.0.0.1, 5436, siriusos_test, siriusos_app, 0006)`, and the HTTP migration router is mounted only under the isolated test harness. Do not bypass or loosen these guards for ad-hoc personal imports.
- **The protected owner-authorized personal migration execution path remains deferred until final integration and cutover preparation** (Phase 2.8), after verified backups of the real development database and IndexedDB workspace are captured outside the repository.
- **The existing 128 MiB source binary limit and 240 MiB archive limit must be evaluated before migrating large personal workspaces** (alongside the 4,096 binary-object count, 32 MiB single-document JSON limit, and 230 MiB expanded archive limit) during Phase 2.6 and prior to live owner cutover so large workspaces are not rejected unexpectedly.
- **Actual server-backed note-editor rendering should be verified during Phase 2.8** end to end with the live backend provider active.

## Implementation retained and extended

The existing browser extractor reads `workspace` and `blobs` in a single transaction, recording JS `undefined` paths in `undefined.json` so schema `0`, `1`, and early-`2` optional omissions do not emit literal `NULL` writes against `NOT NULL` columns carrying database defaults. The [archive format](MIGRATION_ARCHIVE_FORMAT.md) preserves the source snapshot, metadata, preferences, optional values, and verified binary contents. Restoration is insert-only in an empty browser context. The [field inventory](INDEXEDDB_MIGRATION_MAPPING.md) lists each source domain, nested record, and mapping. [Architecture](INDEXEDDB_MIGRATION_ARCHITECTURE.md) describes the publication transaction.

Previously verified backend migration implementation (`e16afe0`) covers historical schema `0`/`1`/early-`2` normalization, `@tiptap/extension-mathematics` / `DOMPurify` apostrophe parity (`f'(x)`), all `11` `CustomDatabase` typed cell slots with blank `""` clearing, decoupled independent reconciliation (`backend/app/domains/migration_reconcile.py`), development-equivalent `0004 -> 0006` rehearsal (`backend/tests/migration_rehearsal.py`), and CLI `--preview` / `--approval` / `--rollback-isolated-run` rehearsal on `siriusos_test`.

Final micro-closure on baseline `e16afe0` resolved two additional review findings cleanly without redesigning the migration engine:
1. **React Rules of Hooks in `src/features/storage/StorageAndDataPage.tsx`**: Moved `exportFingerprint`, `migrationOrigin`, and `exportingMigration` `useState` declarations before the conditional `if (!snapshot) return null;` guard, and added a focused regression test in `src/components/__tests__/components.test.tsx` verifying a clean transition from an unloaded workspace snapshot (`null` render) to a resolved snapshot with interactive migration UI state and zero `console.error` calls.
2. **Backend Docker build-context exclusions (`backend/.dockerignore`)**: Added `siriusos-migration-*.zip`, `siriusos-backup-*.zip`, and `migration-private/` to `backend/.dockerignore` matching root `.dockerignore`. Since `docker` CLI is not installed in this environment, exclusion parity was verified programmatically against synthetic `backend/` build-context paths and `git check-ignore`.

## Conflicts and recovery

Inventory counts matched and differing ID-bearing rows by supplied fields. It identifies registry collisions, preference differences, normalized URLs, database names, object metadata, verified bytes, logical and additional storage, and prior run state. Full graph equivalence is checked on completed replay. Any occupied logical destination blocks a fresh import, including identical records; there is no automatic merge. The planner rejects duplicate IDs, missing targets, cycles, numeric string coercion, and conflicting property keys. A stale approval cannot authorize changes to the reviewed workspace or object inventory. New attempts require a fresh review after changes.

Physical objects are prepared separately under the storage protocol. Logical rows, relationships, and completion share one transaction. A worker advisory lock spans preparation through finalization and excludes rollback. Mutating storage inspection and final deletion take a conflicting shared lock. An interruption can leave recoverable private bytes and a `preparing` ledger entry; a new preview allows retry. A completed replay verifies the destination before reporting success. Rollback requires the completed snapshot and unchanged workspace and file fingerprint, retaining authentication, physical objects, and ledger history. Pre-existing logical records (including unrelated `0004` attachments) block initial execution. See [test evidence](MIGRATION_TESTING_REPORT.md) and [security](MIGRATION_SECURITY_MODEL.md).

## Owner decision

Technical closure for Phase 2.5 (including the `e16afe0` micro-closure fixes) is **complete for isolated environments**, and work stops before Phase 2.6. Before any live development or personal cutover: follow [synthetic operations](MIGRATION_OPERATIONS.md) and [recovery](MIGRATION_RECOVERY_AND_ROLLBACK.md), confirm the live development revision on `5435`, evaluate the `128 MiB` source binary / `240 MiB` archive bounds against the actual personal workspace, capture verified offline PostgreSQL/IndexedDB backups outside Git, obtain explicit Product Owner authorization for Phase 2.6–2.8 and cutover, implement the owner-authorized personal execution path during Phase 2.8, and verify server-backed note-editor rendering end to end during Phase 2.8.

## Final verification and open evidence

- **Micro-closure verification (post-fix on `e16afe0`)**:
  - `npm run typecheck` (`tsc -b`): passed.
  - Focused Vitest (`npx vitest run src/components/__tests__/components.test.tsx`): `9 passed (9)` in `6.95s` (including unloaded-to-loaded `StorageAndDataPage` hook regression test).
  - Full Vitest (`npm test`): `15` test files, `53 passed (53)` in `11.21s`.
  - Production build (`npm run build`), `git diff --check`, and mandatory repository security gate (`scripts/verify_repo_security.ps1`): passed after all final edits (`0` leaks across Gitleaks history, index, working tree, and `dist/`).
  - `backend/.dockerignore`: verified matching exclusion of `siriusos-migration-*.zip`, `siriusos-backup-*.zip`, and `migration-private/` (and preservation of `app/`, `alembic/`, `alembic.ini`, `pyproject.toml`) via static context check and `git check-ignore`; live `docker build` was not executed (`docker` CLI absent).
- **Retained backend & E2E baseline (`e16afe0`, backend code unchanged in micro-closure)**: [test report](MIGRATION_TESTING_REPORT.md) records `102` backend tests (`1` warning, `591.16s`), `7` supplemental live recovery and legacy tests (`51.73s`), `14` nested Playwright Chromium E2E checks (`2.0m`), clean `npm audit` / `pip-audit`, unchanged Bandit (`3` reviewed findings across `25,664` LOC, `0` new), and passing throwaway PG18 `0004 -> 0006` + `siriusos_test` CLI rehearsals.
