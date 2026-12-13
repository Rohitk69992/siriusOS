# SiriusOS Phase 2.7 Engineering Review — Backup & Disaster Recovery

**Milestone Classification:** **Milestone A (Backup & disaster recovery engineering implemented and verified in isolation) — COMPLETE & VERIFIED.** Milestones B & C (genuine owner backup destinations, genuine encryption credentials, automated scheduling activation, and genuine owner backups) remain explicitly deferred until owner configuration and authorization.

---

## A. Repository Baseline

- **Authorized Branch:** `phase2-backend`
- **Baseline Commit:** `f052d69` (Phase 2.7 initial implementation on top of `fbe9dc8`)
- **Architecture:** Local-first React/TypeScript SPA (`IndexedDB` prototype currently active) + self-managed FastAPI (`0.4.0`), SQLAlchemy 2.1, Psycopg 3.3, Alembic (`0006` head), PostgreSQL 18.4 (`siriusos_migrator` DDL / `siriusos_app` least-privilege DML), and SHA-256 content-addressed Private File Vault.
- **Database Schema:** Remained at Alembic revision **`0006`** (`57` ORM domain/auth/storage/migration tables + `alembic_version`, zero ORM drift). No new tables or migrations were required.
- **Development Cluster Isolation:** PostgreSQL `dev` (`127.0.0.1:5435`) stayed stopped and completely untouched throughout Phase 2.7 (`pg_isready` exit `2`).

---

## B. Backup Architecture & Consistency Model

- **Dual-Authority Honesty:** Documented cleanly in [`BACKUP_ARCHITECTURE.md`](BACKUP_ARCHITECTURE.md): server backups protect PostgreSQL + Private File Vault objects; pre-cutover browser IndexedDB workspaces retain owner-controlled ZIP exports (`Download Full Backup (.zip)`) independently until Phase 2.8 migration/cutover.
- **Authoritative Inventory:** [`backend/app/domains/backup/inventory.py`](../../backend/app/domains/backup/inventory.py) captures `schema.json` (tables, columns, PG extensions, `sirius_*` functions, `trg_*` triggers, indexes), `roles.json` (non-secret role attributes & grants), `application.json`, and `recovery-inventory.json` (deterministic canonical `to_jsonb` table row & PK SHA-256 hashes across all 57 tables plus `file_objects` attachment ref counts).
- **DB + File Consistency (Shared Exported PostgreSQL Snapshot):** Coordinated via `destination_lock()`, PostgreSQL session advisory try-locks (`siriusos:backup:worker`, `siriusos:migration:worker`, `siriusos:backup:deletion_hold`), and a `REPEATABLE READ READ ONLY` transaction invoking `SELECT pg_export_snapshot()` inside a brief `publish.lock` / `siriusos:library:publication` window. `publish.lock` releases immediately after 57-table inventory capture and file preflight while the exporting transaction remains open so `pg_dump -Fc -Z 6 --snapshot=<id> --exclude-schema=_siriusos_recovery` executes against the exact identical database snapshot without blocking ordinary concurrent workspace writes. `guard_physical_cleanup()` in [`backend/app/domains/storage.py`](../../backend/app/domains/storage.py) honors `siriusos:backup:deletion_hold` cleanly across both snapshot and object copy phases without altering `Migration in progress` semantics.
- **Versioned Format, Atomic Staging & Catalog Trust Separation:** Writes into private `<dest>/staging/<backup_id>`, validates `envelope.json` + `manifest` + `4` metadata files + `pg_restore --list` + byte-by-byte SHA-256 of every physical object via `verify()`, atomically replaces into `<dest>/backups/<backup_id>`, records durable attempt state in `catalog/backup-attempts.json`, and maintains `catalog/backup-catalog.json`. Disk rebuilds (`rebuild_catalog()`) preserve historical fields in `historicalVerificationState` while resetting active `verificationState = "pending"` and `restoreVerified = false` until freshly verified. Incomplete/crashed runs move to `<dest>/quarantine/`.
- **Authenticated Encryption:** [`backend/app/domains/backup/crypto.py`](../../backend/app/domains/backup/crypto.py) implements chunked AEAD `SRSENC01` using PyCA `cryptography` `AES-256-GCM` + `HKDF-SHA256` (1 MiB bounded chunks, per-file nonce/entry binding, header+chunk+EOF AAD, supporting both 256-bit `*.bkey` files and `Argon2id` passphrases). `cryptography` was updated to **`51.0.1`** in `backend/pyproject.toml`.

---

## C. Scheduling, Diagnostics & Retention

- **Scheduler Infrastructure:** [`backend/app/domains/backup/scheduler.py`](../../backend/app/domains/backup/scheduler.py) + [`scripts/backup_scheduler.ps1`](../../scripts/backup_scheduler.ps1) (Windows Task Scheduler) + Linux `systemd` templates under [`infrastructure/systemd/`](../../infrastructure/systemd/).
- **Safety & Observability:** Missed schedules (`> 1.25 * interval_hours`), interrupted runs, consecutive failures, and distinct secondary media (`st_dev` check) persist honestly in `runtime/scheduler-state.json` and expose redacted owner-authenticated status at `GET /api/v1/backup/status` ([`backup_status.py`](../../backend/app/api/v1/backup_status.py)), keeping `POST /api/v1/backup/{export,restore}` `501` intact.
- **Freshly Verified GFS Retention & Serialization:** [`backend/app/domains/backup/catalog.py`](../../backend/app/domains/backup/catalog.py) enforces Level 1 (`primary`) -> Level 2 (`secondary`) `destination_lock()` acquisition across backup, transfer, pin, verification, restore, and pruning. `apply_retention()` refuses pruning unless durable `backup-attempts.json` & `scheduler-state.json` show no unrecovered failure, fresh `verify_backup_set()` succeeds with active credentials over the newest backup and retained GFS points (marking missing-key errors `verification_unavailable` cleanly and corrupted sets `corrupted`), `>= 1` retained point carries established `restoreVerified` evidence, and live secondary copies re-verify when `require_secondary_copy=True`. Pinned backups, unverified/failed sets, and unrecognized folders are preserved across both manual CLI and scheduled execution.

---

## D. Restoration, Target Authorization & DR Coverage

- **Non-Destructive Target Preflight & Positive Disposable Provenance:** [`backend/app/domains/backup/restore.py`](../../backend/app/domains/backup/restore.py) defaults strictly to non-destructive restoration into fresh empty targets, refuses `dev` (`5435`/`siriusos`), system DBs (`postgres`/`template0`/`template1`), occupied non-disposable schemas, non-empty target storage directories, repo paths, symlinks/junctions, and primary `dest.root` / `backup_dir` subtrees. In-place operational bypass switches (`allow_operational_target`, `confirm_target_db`) were disabled fail-closed and removed from CLI flags. `_preflight_target_cluster_readonly()` checks PG `>= 18` & backup major, `pg_available_extensions`, `pg_control_system()`, occupancy, and two-factor cryptographic disposable target markers (`_siriusos_recovery.disposable_target_marker` + `disposable-recovery-targets.json` `secretHash`) BEFORE any role DDL or backend termination (`--drop-existing-isolated-db`).
- **Restore & Post-Restore Normalization:** Runs `pg_restore --exit-on-error --single-transaction --no-owner --no-privileges`, applies `siriusos_migrator`/`siriusos_app` least-privilege grants, restores deduplicated vault files atomically via `.part` -> SHA-256 check -> `os.replace`, reconciles all 57 tables + `FileObjects` cryptographically, revokes historical `owner_sessions` + unconsumed `owner_bootstrap_tokens` + stale `storage_upload_reservations` while recording `disaster_recovery_session_revocation`, re-reconciles, verifies `Storage.verify_integrity()`, marks `restoreVerified=true` in the catalog, and optionally runs Alembic upgrades + live API smoke probes.
- **Selective & Replacement-Machine Recovery:** `selective-export` recovers `note`, `resource`, `task`, `project`, or `attachment` records cleanly via an ephemeral isolated DB without mutating active DBs; complete machine replacement procedures and emergency checklists live in [`BACKUP_OPERATIONS_AND_DR_RUNBOOK.md`](BACKUP_OPERATIONS_AND_DR_RUNBOOK.md).

---

## E. Defects Found, Targeted Closure & Resolved Findings

### Confirmed Closure Matrix (Targeted Hardening Cycle)

| Confirmed Defect | Root Cause | Implemented Correction | Regression Evidence |
|---|---|---|---|
| **Defect A — Database Snapshot Consistency** | `REPEATABLE READ` snapshot closed before `pg_dump` ran in a second connection, allowing concurrent workspace writes between inventory capture and dump | Exported PG snapshot (`SELECT pg_export_snapshot()`) in `engine.py`, held `snap_conn` open across `pg_dump --snapshot=<id> --exclude-schema=_siriusos_recovery`, released `publish.lock` before dump, rolled back cleanly in `finally` | `test_defect_a_shared_snapshot_concurrent_writes_and_failures` (`notes`, `tasks`, `workspace_preferences.quick_scratchpad`, `entity_relations` concurrent mutations + 57/57 restore reconciliation + failure cleanup) |
| **Defect B — Retention Trust & Serialization** | Pruning trusted historical `verificationState == "verified"` metadata without re-verifying kept artifacts, lacked durable attempt state for CLI retention, and risked concurrent races | Added `backup-attempts.json` ledger, `pending` status on catalog rebuilds, fresh `verify_backup_set()` over kept recovery floor, `restoreVerified >= 1` gate, live secondary media verification, and Level 1->2 `destination_lock()` | `test_defect_b_retention_integrity_and_failure_matrix` (Scenarios A–G) + `test_gfs_retention_policy_and_safeguards` |
| **Defect C — Restore-Target Authorization & Ordering** | Existing occupied target checks relied on caller flags (`allow_operational_target`, `confirm_target_db`, `drop_existing_isolated_db`) without positive disposable provenance or read-only DDL ordering | Disabled operational replacement flags fail-closed, added read-only `_preflight_target_cluster_readonly()` ahead of role DDL, added destination/repo/symlink overlap refusal, enforced two-factor `_siriusos_recovery.disposable_target_marker` + registry SHA-256 provenance | `test_defect_c_restore_target_authorization_and_preflight` (Scenarios A–G) |

### Earlier Phase 2.7 Fixes Preserved

- **`storage.py` `guard_physical_cleanup()` Exception Message Regression:** Separated `"Migration in progress. Retry storage maintenance later."` for `siriusos:migration:worker` cleanly from `"Backup capture in progress. Retry storage maintenance later."` for `siriusos:backup:deletion_hold`.
- **Dependency Vulnerability Resolved:** Upgraded `cryptography` to `>=51.0.1,<52.0` (`51.0.1` clean under `pip-audit`).
- **Static Analysis Cleanup:** Migrated dynamic SQL / check idioms cleanly so Bandit reports `0` High and `0` Medium findings across all `5,217` LOC in `backend/app/domains/backup/` and `backend/app/cli/backup.py`.

---

## F. Complete Verification & Performance Evidence

Full details live in [`BACKUP_TESTING_REPORT.md`](BACKUP_TESTING_REPORT.md):
- **Backend + Backup + Chromium E2E Pytest:** `122 passed, 0 failed, 0 skipped` (`972.46s`), covering all 18 Phase 2.7 tests, 14 Playwright Chromium workflows, storage/restart/concurrency/API/auth/schema tests.
- **Supplemental Live Migration Recovery:** `7 passed` (`58.32s`).
- **Isolated Migration Rehearsal:** `3/3 PASS`.
- **Frontend & Contracts:** `npm run typecheck` passed, `npm run build` passed (`3281` modules), `npm test` passed (`53/53`), `generate_storage_types.py --check` passed, `tests/test_openapi_ts_compatibility.py` passed (`1/1`), `alembic -x target=test check` clean at `0006 (head)`.
- **Measured Performance (`backup_benchmark.py`):**
  - Small (`10.88 MiB` DB + `385.5 KiB` vault): backup `1.94s` (`snapshotTransaction` `1.31s`), retention verify+prune `0.17s`, restore+reconcile `3.21s`.
  - Medium (`11.48 MiB` DB + `32.00 MiB` vault): backup `2.07s` (`snapshotTransaction` `1.36s`), retention verify+prune `0.30s`, restore+reconcile `3.46s`.
  - Large (`12.61 MiB` DB + `192.00 MiB` vault): backup `3.54s` (`maintenanceWindow` `1.02s`, `snapshotTransaction` `1.43s`, `8.01 MiB` peak Python traced heap), retention verify+prune `0.86s`, restore+reconcile `5.63s` (`5.22 MiB` peak Python traced heap).
- **Security Scans:** `scripts/test_security_gate.py` (`18/18`), `pip-audit` (`0` vulns across `47` site-packages; editable workspace packages skipped), `npm audit` (`0` vulns), `bandit` (`0` High / `0` Medium across `5,217` Phase 2.7 LOC; `3` pre-existing Medium in `31,039` total `backend/app` LOC), and mandatory `verify_repo_security.ps1` passed cleanly on final artifacts.

---

## G. Owner-Controlled Operational Prerequisites (Milestones B & C)

Before starting Phase 2.8 or protecting live owner data:
1. Initialize primary backup destination outside `C:\SiriusOS` and `storage_root` (`init-destination --role primary`).
2. Initialize physical secondary / external media destination (`init-destination --role secondary`) and record `SIRIUSOS_BACKUP_SECONDARY_MARKER_ID` if removable.
3. Generate and store the owner backup keyfile (`generate-key`) or high-entropy passphrase **independently** from both backup destinations.
4. Populate `SIRIUSOS_BACKUP_*` settings in `.local/siriusos.env` (never committed).
5. Execute initial manual backup (`create --target dev --type manual`), verify (`verify`), transfer to secondary (`transfer`), and rehearse isolated restore against a scratch database.
6. Explicitly register daily Windows Task Scheduler automation (`scripts\backup_scheduler.ps1 -Action install ... -ConfirmInstall`).
7. Keep IndexedDB ZIP exports up to date alongside server backups until authorized Phase 2.8 cutover.

---

## H. Final File Inventory (Uncommitted Workspace Diff on `phase2-backend`)

- **Created Modules & Scripts:** `backend/app/domains/backup/{__init__.py,catalog.py,crypto.py,destinations.py,engine.py,exceptions.py,inventory.py,restore.py,scheduler.py}`, `backend/app/cli/backup.py`, `backend/app/api/v1/backup_status.py`, `scripts/backup_scheduler.ps1`, `infrastructure/systemd/siriusos-backup.{service,timer}`.
- **Created Test & Benchmark Suites:** `backend/tests/test_backup_crypto_and_destinations.py`, `backend/tests/test_backup_engine_and_recovery.py`, `backend/tests/test_backup_concurrency_retention_scheduler.py`, `backend/tests/test_backup_restore_and_dr_rehearsal.py`, `backend/tests/test_backup_defect_closures.py`, `backend/tests/backup_benchmark.py`.
- **Modified Application & Exclusion Files:** `backend/pyproject.toml`, `backend/app/core/config.py`, `backend/app/domains/storage.py`, `backend/app/cli/__main__.py`, `backend/app/api/v1/router.py`, `infrastructure/env.example`, `.gitignore`, `.dockerignore`, `backend/.dockerignore`, `scripts/verify_repo_security.ps1`.
- **Created / Updated Documentation & OpenAPI:** `docs/backend/{BACKUP_ARCHITECTURE.md,BACKUP_FORMAT_AND_SECURITY.md,BACKUP_OPERATIONS_AND_DR_RUNBOOK.md,BACKUP_TESTING_REPORT.md,PHASE_2_7_REVIEW.md,openapi.v1.json}`, plus cross-links in `AGENTS.md`, `README.md`, `docs/backend/{API_TRACEABILITY_MATRIX,DATABASE_ARCHITECTURE,DATABASE_MIGRATIONS,FILE_LIFECYCLE_AND_RECOVERY,FILE_STORAGE_ARCHITECTURE,FILE_STORAGE_OPERATIONS,MIGRATION_OPERATIONS,MIGRATION_RECOVERY_AND_ROLLBACK,REPOSITORY_SECURITY,REST_API_SPECIFICATION}.md`.
- **Gitignored Checkpoint:** `.local/engineering/phase-2-7-backup-recovery-checkpoint.md`.
