# SiriusOS Phase 2.7 Backup & Disaster Recovery Testing Report

**Scope:** Verified exclusively against isolated test PostgreSQL clusters (`siriusos_test` on `127.0.0.1:5436` and ephemeral loopback PostgreSQL 18 clusters under `pytest` temporary directories) and disposable external filesystem roots. No tests touched `dev` (`127.0.0.1:5435`), genuine `.local/siriusos.env` credentials, or genuine IndexedDB profiles.

---

## 1. Execution Summary (Final Code State)

All suites below executed cleanly on the final Phase 2.7 code state (after resolving Defects A, B, and C cleanly across `backend/app/domains/backup/` and `backend/app/cli/backup.py`, plus `backup_benchmark.py` run after adding `snapshotTransactionMs` / `retentionVerificationMs`):

| Verification Suite | Command | Outcome | Observed Scope & Notes |
|---|---|---|---|
| **Full Backend + Backup + Chromium E2E Pytest** | `SIRIUSOS_USE_TEST_DB=1 RUN_STORAGE_BROWSER=1 RUN_STORAGE_RESOURCES=1 RUN_STORAGE_BENCH=1 RUN_WORKSPACE_E2E=1 RUN_MIGRATION_LARGE=1 .\.venv\Scripts\python.exe -m pytest -ra --tb=short` | **122 passed, 0 failed, 0 skipped** (`972.46s` / `16m12s`) | Includes 18 Phase 2.7 backup/DR tests (15 baseline + 3 Defect A/B/C closure tests), 14 Playwright Chromium E2E workflows inside `test_workspace_e2e`, restart/crash/performance/storage/auth/API/schema tests; 1 `StarletteDeprecationWarning` (`httpx` w/ `TestClient`) |
| **Supplemental Live Migration Recovery** | `.\.venv\Scripts\python.exe -m pytest tests/migration_live_recovery.py -ra --tb=short` (w/ `RUN_STORAGE_BROWSER=1`) | **7 passed, 0 failed, 0 skipped** (`58.32s`) | Live crash/resume recovery, archive security limits (`path`, `compressed`, `symlink`, `oversize`), sparse legacy readback |
| **Isolated PG Upgrade & Migration Rehearsal** | `.\.venv\Scripts\python.exe tests/migration_rehearsal.py` | **3/3 PASS** (`exit 0`) | `0001`–`0006` chain, `0004`->`0006` dev-equivalent upgrade, Chromium Phase 2.5 import & post-migration dump/restore reconciliation |
| **Phase 2.7 Benchmark Suite** | `.\.venv\Scripts\python.exe tests\backup_benchmark.py` | **Passed** (`exit 0`, all 3 profiles) | Small, Medium, and Large (`~192 MiB` vault) isolated cluster capture (`snapshotTransactionMs`), verification, `retentionVerificationMs`, restore, and 57-table reconciliation timings |
| **Frontend Regression Suite** | `npm test` | **53 passed, 0 failed** (`15` files, `17.04s`) | Full Vitest UI, auth flow, PDF/KaTeX security, IndexedDB archive & dashboard tests |
| **TypeScript & Production Bundle** | `npm run typecheck` + `npm run build` | **Passed** (`exit 0`) | `tsc -b` + Vite `8.4.1` production bundle (`3281` modules transformed) |
| **OpenAPI & Generated Types Sync** | `python scripts/generate_storage_types.py --check` & `tests/test_openapi_ts_compatibility.py` | **Passed** (`1 passed in 3.19s`) | `docs/backend/openapi.v1.json` matches app routes (`GET /api/v1/backup/status` added; `POST /api/v1/backup/{export,restore}` remain `501`) |
| **Alembic Schema Consistency** | `alembic -x target=test current` & `alembic -x target=test check` | **Passed** (`0006 (head)`, zero drift) | Same as Phase 2.6; zero new tables/migrations added |

---

## 2. Phase 2.7 Recovery, Failure-Injection & Concurrency Matrix

Executed cleanly across five dedicated test modules (`18` test items total in `test_backup_*.py`, all `PASSED`):

### 2.1 Cryptography, Integrity & Destination Validation (`test_backup_crypto_and_destinations.py` — 7 cases)

- **`test_key_generation_and_loading_boundaries`:** Enforces off-repo key placement, `0o600` keyfile permissions (POSIX), overwrite guard (`--force`), `keyId` mismatch detection, non-secret `__repr__`, and `>= 12`-char passphrase enforcement.
- **`test_streaming_aead_roundtrip_keyfile_and_passphrase[0|17|1048576|2097289]` (4 cases):** Verifies zero-byte, small, exact 1 MiB chunk-boundary, and multi-chunk (`2 MiB + 137 B`) streaming AES-256-GCM encryption & decryption with chunked SHA-256 comparison.
- **`test_wrong_key_tampering_truncation_trailing_and_entry_swap_detection`:** Verifies fail-closed rejection on wrong keyfile, wrong passphrase, byte flip tampering, truncated final chunk, malicious appended trailing bytes, and entry-swapped ciphertext (`expected_entry_name` HKDF mismatch).
- **`test_destination_validation_identity_and_isolation`:** Verifies repo-internal rejection, primary/source vault overlap rejection, unapproved synchronized cloud folder (`OneDrive`) rejection, missing drive refusal (no auto-creation of disconnected external destinations), `..` traversal rejection, symlink rejection, and primary == secondary collision rejection.

### 2.2 Consistent Capture, Verification & Failure Injection (`test_backup_engine_and_recovery.py` — 2 cases)

- **`test_encrypted_backup_verify_secondary_transfer_and_catalog_rebuild`:**
  - Seeds rich multi-domain PostgreSQL records + KaTeX math markup + deduplicated PDFs (shared `FileObject` referenced by 2 logical `Attachments`) + trashed PDF (`deleted_at` set).
  - Verifies zero workspace titles/hashes leak into plaintext `envelope.json` and that `manifest.senc` replaces plaintext `manifest.json`.
  - Transfers encrypted backup to secondary destination (`transfer_to_secondary`), verifies all transferred artifacts independently, deletes `backup-catalog.json`, and reconstructs full catalog from disk (`rebuild_catalog`).
- **`test_backup_integrity_tampering_and_failure_injection`:**
  - Blocks unencrypted transfer onto secondary destination by default.
  - Injects crashes across **6 lifecycle stages** (`after_created`, `before_pg_dump`, `after_pg_dump`, `after_object`, `before_encrypt_dump`, `before_manifest`): confirms `staging/` stays empty, failed runs isolate in `quarantine/`, and previous valid backups stay intact.
  - Simulates orphaned crash staging directory (`reconcile_interrupted_staging`) -> moved to `quarantine/interrupted-*`.
  - Tests unreachable database (`port 59999` -> `BackupDatabaseError`), same-size source physical byte corruption (`BackupIntegrityError`), missing source physical file (`BackupIntegrityError`), wrong key (`BackupCryptoError`), truncated `.dump.senc`, unsupported `formatVersion=999` (`BackupCompatibilityError`), unexpected rogue files in backup directory, symlink/junction injection inside backup directory, and plaintext tampering (`missing_dump`, `corrupt_dump`, `missing_obj`, `same_size_obj`, `mod_manifest`).
  - Verifies passphrase-based (`argon2id-hkdf-sha256`) full backup & verification roundtrip.

### 2.3 Concurrency, Retention & Scheduling (`test_backup_concurrency_retention_scheduler.py` — 3 cases)

- **`test_backup_concurrency_upload_deletion_migration_and_overlap`:**
  - Concurrent `FileLock(backup.lock)` rejects overlapping backup (`BackupConflictError`).
  - Active `siriusos:migration:worker` lock rejects backup capture cleanly.
  - Inside an active quiesced backup window (`inside_quiesced_window`): concurrent `Ingestion` upload waits/completes cleanly AFTER the window rather than racing; physical deletion calls (`guard_physical_cleanup` / `finalize_pending_deletion`) see `siriusos:backup:deletion_hold` and defer physical file unlinking (`Backup capture in progress`), keeping the captured snapshot 100% consistent (`pre_fo_digest == post_fo_digest` verified).
  - Also confirms normal `test_migration_coordinator_excludes_overlap` (`"Migration in progress"`) remains untouched.
- **`test_scheduler_status_api_cli_and_windows_task_lifecycle`:**
  - Exercises `python -m app.cli backup {generate-key, init-destination, create, list, status, verify, schedule show-commands}`, verifies `GET /api/v1/backup/status` fails closed `401` unauthenticated and returns redacted owner-authenticated JSON after unlock, verifies missed schedule detection (`recoveryPointAgeSeconds > 1.25 * interval`), interrupted-run detection (`lastStatus="interrupted"`), failed-run state (`consecutiveFailures`), and temporary Windows Task Scheduler register -> status -> disable -> remove lifecycle (`SiriusOS-Backup-Test-*`, removed cleanly in `finally`).
- **`test_gfs_retention_policy_and_safeguards`:**
  - Tests deterministic multi-month synthetic backup catalog with GFS daily/weekly/monthly retention preview vs confirmed prune (`--confirm-prune`).
  - Confirms envelope-only synthetic catalog entries (lacking real recoverable backup artifacts) cannot satisfy fresh verification and are safely refused, confirms `backup-attempts.json` failed-attempt refusal, and validates pinning, unverified-item preservation, `require_secondary_copy` protection, unrecognized directory preservation, and the minimum floor.

### 2.4 Restoration, Target Protection, Historical Schema & Full E2E DR Rehearsal (`test_backup_restore_and_dr_rehearsal.py` — 3 cases)

- **`test_full_end_to_end_disaster_recovery_rehearsal`:**
  - Launches disposable source PostgreSQL 18 cluster `A` + vault + owner account + leaked pre-backup session cookie + rich domain entities (KaTeX math note + revision, typed custom DB values, duplicate logical attachments sharing one physical file, trashed attachment) -> captures encrypted backup -> verifies -> copies & verifies on secondary -> **destroys original cluster `A` and source vault completely**.
  - Launches completely fresh replacement PostgreSQL 18 cluster `B` + clean empty vault -> restores from secondary -> confirms exact 57-table pre-normalization cryptographic reconciliation (`verifiedTables=57`), security normalization revoking historical `owner_sessions` (`disaster_recovery_session_revocation` audit event), post-normalization reconciliation (`53` non-auth + `4` auth-normalized tables), least-privilege `siriusos_app` schema restrictions, **cluster restart persistence**, rejection of old pre-backup session cookie (`401`), owner `/api/v1/auth/unlock` login with original password, full domain + attachment SHA-256 readback, Trash visibility, and functional new backup capture on the recovered cluster!
- **`test_restore_preflight_protects_dev_occupied_and_corrupted_targets`:**
  - Refuses default `dev` target (`127.0.0.1:5435/siriusos`), system DBs (`postgres`), active storage paths, occupied non-empty PostgreSQL schemas, non-empty target storage directories, insufficient disk headroom (`BackupPreflightError`), and incompatible PG major requirement.
- **`test_historical_0004_restore_and_selective_recovery_and_reconciliation_mismatch`:**
  - Restores an authentic Alembic revision `0004` cluster dump, confirms exact `0004` schema state pre-upgrade, upgrades cleanly to `0006` + `alembic check` cleanly, captures `0006` encrypted backup, verifies `selective-export` for both `note` and `attachment` (JSON + binary readback) inside an ephemeral DB without polluting primary clusters, tests interrupted mid-object restore cleanup, and confirms `reconcile_restored_database()` catches deliberate silent single-row field modification (`BackupReconciliationError`).

### 2.5 Targeted Defect Closures (`test_backup_defect_closures.py` — 3 cases)

- **`test_defect_a_shared_snapshot_concurrent_writes_and_failures`:**
  - Uses the `after_snapshot_before_pg_dump` synchronization barrier to commit real workspace writes on a separate PostgreSQL connection (updating a note title, inserting a new note, completing a task, updating `workspace_preferences.quick_scratchpad`, and inserting an `entity_relations` edge) **after** `pg_export_snapshot()` + 57-table inventory capture and **before** `pg_dump --snapshot=<id>` executes.
  - Verifies concurrent writes remain committed on the source DB while isolated restoration + `reconcile_restored_database()` passes `57/57` tables strictly matching snapshot `S`. Also tests exceptions injected at `after_snapshot_before_pg_dump` and `before_pg_dump` cleanly roll back the exporting connection, quarantine failed staging, preserve older verified backups, and permit a subsequent healthy backup.
- **`test_defect_b_retention_integrity_and_failure_matrix`:**
  - Exercises Scenarios A–G with real encrypted backup sets on isolated PostgreSQL 18 clusters:
    - **Scenario A (Corrupted latest):** Creates encrypted `A` (restore-verified) and newer `B`, corrupts `B`'s `workspace.dump.senc`, confirms `apply_retention()` refuses pruning, marks `B` `corrupted`, preserves `A`, and restores `A` cleanly (`exactReconciliation.ok == True`).
    - **Scenario B (Missing latest object):** Deletes an encrypted vault `.senc` object from `B` and confirms `apply_retention()` refuses pruning.
    - **Scenario C (Missing / wrong credentials):** Invokes retention with `key_spec=None` and `wrong_spec` and confirms safe refusal (`BackupPreflightError`) without corrupting intact artifacts.
    - **Scenario D (Latest attempt failed):** Injects a backup failure (`backup-attempts.json` updated) and proves BOTH manual CLI (`python -m app.cli backup retention apply --confirm-prune`) and scheduled `run_scheduled_backup(..., apply_retention_prune=True)` preserve older healthy backups.
    - **Scenario E (Concurrency):** Holds `destination_lock()` inside an active `restore_backup()` (`before_pg_restore`) and confirms concurrent `apply_retention(..., lock_timeout=0.0)` and `set_backup_pinned(..., lock_timeout=0.0)` reject cleanly with `BackupConflictError`.
    - **Scenario F (Catalog rebuild trust):** Deletes `backup-catalog.json`, calls `rebuild_catalog()`, confirms entries reset to `verificationState="pending"` / `restoreVerified=False` with `historicalVerificationState="verified"`, confirms integrity-only re-verification still refuses pruning without `restoreVerified` evidence, and restores `B` to establish the floor.
    - **Scenario G (Live secondary check + authorized pruning):** Creates `C`, pins `B`, enforces missing secondary copy refusal (`require_secondary_copy=True`), catches corrupted secondary dump ciphertext, and completes real CLI pruning of `A` cleanly once `C` and secondary media pass fresh checks.
- **`test_defect_c_restore_target_authorization_and_preflight`:**
  - Exercises Scenarios A–G against a multi-database disposable PostgreSQL 18 cluster:
    - **Scenario A (Unrelated occupied DB):** Creates `client_ledger` + role `ledger_reader` + sentinel row `(42, 'DO_NOT_OVERWRITE')` + open session, calls `restore_backup(..., drop_existing_isolated_db=True)`, confirms `BackupPreflightError` refusal while `client_ledger`, sentinel row, active connection, and grants remain intact.
    - **Scenario B (Disabled operational bypass):** Confirms `allow_operational_target=True` / `confirm_target_db` fail unconditionally in `restore_backup()` and CLI `restore --allow-operational-target` exits `2`.
    - **Scenario C (Host alias & forged SQL marker):** Creates `siriusos_fake_alias` with a forged `_siriusos_recovery.disposable_target_marker` absent from `disposable-recovery-targets.json` and connects via `localhost`, confirming `BackupPreflightError` refusal.
    - **Scenario D (Incompatible version before role DDL):** Confirms incompatible `formatVersion=99` fails `BackupCompatibilityError` before creating role `siriusos_uncreated_role`.
    - **Scenario E (Positive disposable target):** Provisions `iso_rehearsal` via `provision_disposable_recovery_database()`, seeds scratch table noise, drops & restores cleanly via `localhost` with `drop_existing_isolated_db=True`, and confirms `client_ledger` remains untouched.
    - **Scenario F (Path overlap / escape):** Refuses targets overlapping the backup repository root, Git repo root, or an escaping symlink/junction.
    - **Scenario G (Interrupted restore):** Injects failure at `during_object_restore` and confirms subsequent retry against the partially populated DB is refused cleanly (`BackupPreflightError`).

---

## 3. Measured Performance & Resource Benchmarks (`backup_benchmark.py`)

Measured on Windows 11 (`AMD Ryzen 5 5600H`, `12` logical processors, `13.86 GiB` physical RAM, local SSD, disposable PostgreSQL 18.4 clusters, PyCA AES-256-GCM 1 MiB chunked streaming):

| Metric | Small (`50` notes, `50` tasks, `3` x 128 KiB PDFs, `6` attach) | Medium (`500` notes, `500` tasks, `8` x 4 MiB PDFs, `24` attach) | Large (`1500` notes, `1500` tasks, `8` x 24 MiB PDFs, `24` attach) |
|---|---|---|---|
| **Database Size** (`pg_database_size`) | `11,409,087 B` (`10.88 MiB`) | `12,039,871 B` (`11.48 MiB`) | `13,219,519 B` (`12.61 MiB`) |
| **Vault Size** (unique objects on disk) | `394,794 B` (`385.5 KiB`) | `33,558,656 B` (`32.00 MiB`) | `201,330,832 B` (`192.00 MiB`) |
| **Final Encrypted Backup Size** | `655,097 B` (`639.7 KiB`) | `33,897,920 B` (`32.33 MiB`) | `201,828,890 B` (`192.48 MiB`) |
| **Maintenance Window (`publish.lock`)** | `800.83 ms` | `1,019.82 ms` | `1,017.45 ms` |
| **Open Exported Snapshot Transaction** | `1,305.62 ms` | `1,361.27 ms` | `1,427.71 ms` |
| **`pg_dump -Fc -Z 6 --snapshot=...` Duration** | `491.58 ms` | `339.00 ms` | `400.09 ms` |
| **Object Streaming + Encrypt Duration** | `24.68 ms` | `191.42 ms` | `986.41 ms` |
| **Metadata/Dump Encryption Duration** | `42.77 ms` | `42.27 ms` | `39.01 ms` |
| **In-Staging Pre-Publish Verification** | `272.27 ms` | `281.50 ms` | `801.45 ms` |
| **Total Backup Creation Time** | **`1,944.69 ms`** | **`2,071.25 ms`** | **`3,541.09 ms`** |
| **Standalone `verify_backup_set()`** | `128.33 ms` | `229.83 ms` | `804.85 ms` |
| **Retention Fresh Verify + Prune Duration** | `170.47 ms` | `303.15 ms` | `860.80 ms` |
| **`pg_restore` Duration** | `770.19 ms` | `754.98 ms` | `770.62 ms` |
| **File Decrypt + Verify + Restore** | `121.69 ms` | `373.89 ms` | `1,332.23 ms` |
| **57-Table Reconcile + Norm + Storage Verify** | `1,553.91 ms` | `1,449.48 ms` | `2,036.82 ms` |
| **Total Isolated Restore Time** | **`3,214.54 ms`** | **`3,462.17 ms`** | **`5,626.45 ms`** |
| **Peak Python Traced Memory (Backup / Restore)** | `4.16 MiB` / `5.22 MiB` | `7.99 MiB` / `5.45 MiB` | `8.01 MiB` / `5.22 MiB` |
| **Peak Process Working Set (`K32GetProcessMemoryInfo`)** | `189.34 MiB` | `206.02 MiB` | `409.79 MiB` |
| **Disk Delta After Backup** | `2.49 MiB` | `32.39 MiB` | `191.32 MiB` |

*Observations:* Moving `pg_dump --snapshot=<id>` outside `publish.lock` shortened the storage publication window on the `192 MiB` profile from `1,304.25 ms` to `1,017.45 ms` while holding the read-only exported snapshot open cleanly (`1.43s`) with zero write blocking. Peak Python traced heap during backup stayed at `~8.0 MiB` (`8,397,604 B`) across the `192 MiB` large encrypted profile (`O(1)` streaming). Fresh retention verification + catalog rebuild + safe pruning completed in `170 ms` (`small`), `303 ms` (`medium`), and `861 ms` (`large`). Full isolated restore + 57-table reconciliation completed in `5.63s` on the `192 MiB` large profile, remaining well inside the proposed `< 60 minute` local medium-workspace RTO target. Notice that browser IndexedDB migration archive capacities (~128 MiB binary ceiling / 240 MiB archive ceiling documented in Phase 2.5/2.6) remain distinct and tighter than backend Phase 2.7 backup limits.

---

## 4. Static Security, Dependency Audit & Repository Gate

| Check | Command | Result | Limitations & Notes |
|---|---|---|---|
| **Security Gate Suite** | `python scripts/test_security_gate.py` | **18/18 passed** (`exit 0`) | Covers clean/rename/delete/binary/index/working/candidate/history/ignored/branch/tag/allowed-path/dist/invalid/missing/skipped/interrupted/unexpected |
| **Git Tracked Exclusions** | `git ls-files -ci --exclude-standard` | **Clean** (empty output) | Confirms `.local/`, `*.senc`, `*.bkey`, `backup-catalog.json`, `backup-attempts.json`, `disposable-recovery-targets.json`, etc. untracked; `git check-ignore` verified |
| **Python Dependency Audit** | `uvx pip-audit --path backend/.venv/Lib/site-packages --progress-spinner off` | **0 known vulns** (`47` packages audited, `exit 0`) | Skips unpublished editable workspace packages `siriusos-backend (0.2.0)` and `siriusos-database (0.1.0)` |
| **JavaScript Dependency Audit** | `npm audit --json` | **0 vulns** (`exit 0`, all severity levels `0`) | Clean across prod/dev/optional/peer graphs |
| **Bandit Static Analysis** | `uvx bandit -q -r backend/app -f json` | **0 High, 3 Medium (pre-existing), 13 Low** (`31,039` LOC across `backend/app`; `0` High / `0` Medium across `5,217` LOC in `domains/backup/` + `cli/backup.py`) | Pre-existing Medium findings sit outside Phase 2.7 (`migration_rehearsal.py:47` `B608`, `config.py:356,360` `B104`); all 13 Low in backup modules are `B404`/`B603` fixed-arg `shell=False` subprocesses (`pg_dump`/`pg_restore`/`alembic`/`git`/`powershell`) |
| **Mandatory Secret & Artifact Gate** | `powershell -ExecutionPolicy Bypass -File scripts\verify_repo_security.ps1` | **Verified cleanly post-docs** | See [`PHASE_2_7_REVIEW.md`](PHASE_2_7_REVIEW.md) for final post-doc execution result |
