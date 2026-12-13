# SiriusOS Phase 2.7 Engineering Review — Backup & Disaster Recovery

**Milestone Classification:** **Milestone A (Backup & disaster recovery engineering implemented and verified in isolation) — COMPLETE & VERIFIED.** Milestones B & C (genuine owner backup destinations, genuine encryption credentials, automated scheduling activation, and genuine owner backups) remain explicitly deferred until owner configuration and authorization.

---

## A. Repository Baseline

- **Authorized Branch:** `phase2-backend`
- **Baseline Commit:** `fbe9dc8` (clean working tree prior to Phase 2.7)
- **Architecture:** Local-first React/TypeScript SPA (`IndexedDB` prototype currently active) + self-managed FastAPI (`0.4.0`), SQLAlchemy 2.1, Psycopg 3.3, Alembic (`0006` head), PostgreSQL 18.4 (`siriusos_migrator` DDL / `siriusos_app` least-privilege DML), and SHA-256 content-addressed Private File Vault.
- **Database Schema:** Remained at Alembic revision **`0006`** (`57` ORM domain/auth/storage/migration tables + `alembic_version`, zero ORM drift). No new tables or migrations were required.
- **Development Cluster Isolation:** PostgreSQL `dev` (`127.0.0.1:5435`) stayed stopped and completely untouched throughout Phase 2.7 (`pg_isready` confirmed unreachable/untouched).

---

## B. Backup Architecture & Consistency Model

- **Dual-Authority Honesty:** Documented cleanly in [`BACKUP_ARCHITECTURE.md`](BACKUP_ARCHITECTURE.md): server backups protect PostgreSQL + Private File Vault objects; pre-cutover browser IndexedDB workspaces retain owner-controlled ZIP exports (`Download Full Backup (.zip)`) independently until Phase 2.8 migration/cutover.
- **Authoritative Inventory:** [`backend/app/domains/backup/inventory.py`](../../backend/app/domains/backup/inventory.py) captures `schema.json` (tables, columns, PG extensions, `sirius_*` functions, `trg_*` triggers, indexes), `roles.json` (non-secret role attributes & grants), `application.json`, and `recovery-inventory.json` (deterministic canonical `to_jsonb` table row & PK SHA-256 hashes across all 57 tables plus `file_objects` attachment ref counts).
- **DB + File Consistency:** Coordinated via `FileLock(backup.lock)`, PostgreSQL session advisory try-locks (`siriusos:backup:worker`, `siriusos:migration:worker`, `siriusos:backup:deletion_hold`), and a sub-second-to-~1.3s bounded quiesced capture window (`FileLock(publish.lock)` + `siriusos:library:publication`) using `REPEATABLE READ READ ONLY` + `pg_dump -Fc -Z 6` + pre/post `file_objects` digest check. `guard_physical_cleanup()` in [`backend/app/domains/storage.py`](../../backend/app/domains/storage.py) honors `siriusos:backup:deletion_hold` cleanly without altering `Migration in progress` error semantics.
- **Versioned Format, Atomic Staging & Catalog:** Writes into private `<dest>/staging/<backup_id>`, validates `envelope.json` + `manifest` + `4` metadata files + `pg_restore --list` + byte-by-byte SHA-256 of every physical object via `verify()`, atomically replaces into `<dest>/backups/<backup_id>`, and maintains `<dest>/catalog/backup-catalog.json` (rebuildable from disk without PostgreSQL). Incomplete/crashed runs move to `<dest>/quarantine/`.
- **Authenticated Encryption:** [`backend/app/domains/backup/crypto.py`](../../backend/app/domains/backup/crypto.py) implements chunked AEAD `SRSENC01` using PyCA `cryptography` `AES-256-GCM` + `HKDF-SHA256` (1 MiB bounded chunks, per-file nonce/entry binding, header+chunk+EOF AAD, supporting both 256-bit `*.bkey` files and `Argon2id` passphrases). `cryptography` was updated to **`51.0.1`** in `backend/pyproject.toml`.

---

## C. Scheduling, Diagnostics & Retention

- **Scheduler Infrastructure:** [`backend/app/domains/backup/scheduler.py`](../../backend/app/domains/backup/scheduler.py) + [`scripts/backup_scheduler.ps1`](../../scripts/backup_scheduler.ps1) (Windows Task Scheduler) + Linux `systemd` templates under [`infrastructure/systemd/`](../../infrastructure/systemd/).
- **Safety & Observability:** Missed schedules (`> 1.25 * interval_hours`), interrupted runs, consecutive failures, and distinct secondary media (`st_dev` check) persist honestly in `runtime/scheduler-state.json` and expose redacted owner-authenticated status at `GET /api/v1/backup/status` ([`backup_status.py`](../../backend/app/api/v1/backup_status.py)), keeping `POST /api/v1/backup/{export,restore}` `501` intact.
- **Safeguarded GFS Retention:** [`backend/app/domains/backup/catalog.py`](../../backend/app/domains/backup/catalog.py) supports non-destructive `preview` (`7` daily / `4` weekly / `6` monthly configurable) and `--confirm-prune` `apply`, protecting pinned backups, failed/unverified items, missing-secondary items (`--require-secondary-copy`), unknown folders, failed latest backup runs, and the mandatory `>= 1` usable verified floor.

---

## D. Restoration, Security Normalization & DR Coverage

- **Target Preflight Protection:** [`backend/app/domains/backup/restore.py`](../../backend/app/domains/backup/restore.py) refuses `dev` (`5435`/`siriusos`), system DBs, occupied targets, active storage/backup trees, repo paths, insufficient space, or incompatible PG/Alembic versions unless explicitly isolated (or doubly confirmed for future authorized operational maintenance).
- **Restore & Post-Restore Normalization:** Runs `pg_restore --exit-on-error --single-transaction --no-owner --no-privileges`, applies `siriusos_migrator`/`siriusos_app` least-privilege grants, restores deduplicated vault files atomically via `.part` -> SHA-256 check -> `os.replace`, reconciles all 57 tables + `FileObjects` cryptographically, revokes historical `owner_sessions` + unconsumed `owner_bootstrap_tokens` + stale `storage_upload_reservations` while recording `disaster_recovery_session_revocation`, re-reconciles, verifies `Storage.verify_integrity()`, and optionally runs Alembic upgrades + live API smoke probes.
- **Selective & Replacement-Machine Recovery:** `selective-export` recovers `note`, `resource`, `task`, `project`, or `attachment` records cleanly via an ephemeral isolated DB without mutating active DBs; complete machine replacement procedures and emergency checklists live in [`BACKUP_OPERATIONS_AND_DR_RUNBOOK.md`](BACKUP_OPERATIONS_AND_DR_RUNBOOK.md).

---

## E. Defect Found & Fixed During Phase 2.7

- **`storage.py` `guard_physical_cleanup()` Exception Message Regression:** Full regression caught `test_migration_coordinator_excludes_overlap` failing because the initial Phase 2.7 edit combined the migration lock error message with backup wording. Fixed in [`backend/app/domains/storage.py`](../../backend/app/domains/storage.py) by preserving `"Migration in progress. Retry storage maintenance later."` for `siriusos:migration:worker` separately from `"Backup capture in progress. Retry storage maintenance later."` for `siriusos:backup:deletion_hold`. Re-verified across all `119` backend tests (`0` failures).
- **Dependency Vulnerability Resolved:** Initial `pip-audit` flagged `cryptography==46.0.7` OpenSSL/name-constraint PyPI wheel advisories. Upgraded dependency constraint to `"cryptography>=51.0.1,<52.0"` (`51.0.1` installed); re-running `pip-audit` returned **0 known vulnerabilities**.
- **Static Analysis Cleanup:** Eliminated `B101` `assert` checks, `B110` silent exception catches, `B106` placeholder field, `B607` unqualified `git` invocation, and `B608` string-interpolated SQL in [`inventory.py`](../../backend/app/domains/backup/inventory.py) and [`restore.py`](../../backend/app/domains/backup/restore.py) (migrated to SQLAlchemy Core expressions), leaving zero Medium/High Bandit findings across Phase 2.7 modules.

---

## F. Complete Verification & Performance Evidence

Full details live in [`BACKUP_TESTING_REPORT.md`](BACKUP_TESTING_REPORT.md):
- **Backend + Backup + Chromium E2E Pytest:** `119 passed, 0 failed, 0 skipped` (`815.77s`), covering all 15 Phase 2.7 tests, 14 Playwright Chromium workflows, storage/restart/concurrency/API/auth/schema tests.
- **Supplemental Live Migration Recovery:** `7 passed` (`50.11s`).
- **Isolated Migration Rehearsal:** `3/3 PASS`.
- **Frontend & Contracts:** `npm run typecheck` passed, `npm run build` passed (`3281` modules), `npm test` passed (`53/53`), `generate_storage_types.py --check` passed, `alembic -x target=test check` clean at `0006 (head)`.
- **Measured Performance (`backup_benchmark.py`):**
  - Small (`10.88 MiB` DB + `385.5 KiB` vault): backup `1.44s`, restore+reconcile `2.87s`.
  - Medium (`11.47 MiB` DB + `32.0 MiB` vault): backup `1.93s`, restore+reconcile `3.37s`.
  - Large (`12.59 MiB` DB + `192.0 MiB` vault): backup `3.16s` (`7.90 MiB` peak Python traced heap), restore+reconcile `5.35s` (`5.21 MiB` peak Python traced heap), `1.30s` maintenance window.
- **Security Scans:** `scripts/test_security_gate.py` (`18/18`), `pip-audit` (`0` vulns; editable workspace packages skipped), `npm audit` (`0` vulns across `389` deps), `bandit` (`0` High; `0` Medium in Phase 2.7 modules), and mandatory `verify_repo_security.ps1` passed cleanly on final artifacts.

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
- **Created Test & Benchmark Suites:** `backend/tests/test_backup_crypto_and_destinations.py`, `backend/tests/test_backup_engine_and_recovery.py`, `backend/tests/test_backup_concurrency_retention_scheduler.py`, `backend/tests/test_backup_restore_and_dr_rehearsal.py`, `backend/tests/backup_benchmark.py`.
- **Modified Application & Exclusion Files:** `backend/pyproject.toml`, `backend/app/core/config.py`, `backend/app/domains/storage.py`, `backend/app/cli/__main__.py`, `backend/app/api/v1/router.py`, `infrastructure/env.example`, `.gitignore`, `.dockerignore`, `backend/.dockerignore`, `scripts/verify_repo_security.ps1`.
- **Created / Updated Documentation & OpenAPI:** `docs/backend/{BACKUP_ARCHITECTURE.md,BACKUP_FORMAT_AND_SECURITY.md,BACKUP_OPERATIONS_AND_DR_RUNBOOK.md,BACKUP_TESTING_REPORT.md,PHASE_2_7_REVIEW.md,openapi.v1.json}`, plus cross-links in `AGENTS.md`, `README.md`, `docs/backend/{API_TRACEABILITY_MATRIX,DATABASE_ARCHITECTURE,DATABASE_MIGRATIONS,FILE_LIFECYCLE_AND_RECOVERY,FILE_STORAGE_ARCHITECTURE,FILE_STORAGE_OPERATIONS,MIGRATION_OPERATIONS,MIGRATION_RECOVERY_AND_ROLLBACK,REPOSITORY_SECURITY,REST_API_SPECIFICATION}.md`.
- **Gitignored Checkpoint:** `.local/engineering/phase-2-7-backup-recovery-checkpoint.md`.
