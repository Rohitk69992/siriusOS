# SiriusOS Phase 2.7 Backup & Disaster Recovery Testing Report

**Scope:** Verified exclusively against isolated test PostgreSQL clusters (`siriusos_test` on `127.0.0.1:5436` and ephemeral loopback PostgreSQL 18 clusters under `pytest` temporary directories) and disposable external filesystem roots. No tests touched `dev` (`127.0.0.1:5435`), genuine `.local/siriusos.env` credentials, or genuine IndexedDB profiles.

---

## 1. Execution Summary (Final Code State)

All suites below executed cleanly **after** the final code edit (`storage.py` `guard_physical_cleanup` message restoration, `cryptography==51.0.1`, and Bandit hardening across `backend/app/domains/backup/`):

| Verification Suite | Command | Outcome | Observed Scope & Notes |
|---|---|---|---|
| **Full Backend + Backup + Chromium E2E Pytest** | `SIRIUSOS_USE_TEST_DB=1 RUN_STORAGE_BROWSER=1 RUN_STORAGE_RESOURCES=1 RUN_STORAGE_BENCH=1 RUN_WORKSPACE_E2E=1 RUN_MIGRATION_LARGE=1 .\.venv\Scripts\python.exe -m pytest -ra --tb=short` | **119 passed, 0 failed, 0 skipped** (`815.77s` / `13m35s`) | Includes 15 Phase 2.7 backup/DR tests, 14 Playwright Chromium E2E workflows inside `test_workspace_e2e`, restart/crash/performance/storage/auth/API/schema tests; 1 `StarletteDeprecationWarning` (`httpx` w/ `TestClient`) |
| **Supplemental Live Migration Recovery** | `.\.venv\Scripts\python.exe -m pytest tests/migration_live_recovery.py -ra --tb=short` (w/ `RUN_STORAGE_BROWSER=1`) | **7 passed, 0 failed, 0 skipped** (`50.11s`) | Live crash/resume recovery, archive security limits (`path`, `compressed`, `symlink`, `oversize`), sparse legacy readback |
| **Isolated PG Upgrade & Migration Rehearsal** | `.\.venv\Scripts\python.exe tests/migration_rehearsal.py` | **3/3 PASS** (`REHEARSAL_EXIT=0`) | `0001`–`0006` chain, `0004`->`0006` dev-equivalent upgrade, Chromium Phase 2.5 import & post-migration dump/restore reconciliation |
| **Phase 2.7 Benchmark Suite** | `.\.venv\Scripts\python.exe tests\backup_benchmark.py` | **Passed** (`exit 0`, all 3 profiles) | Small, Medium, and Large (`~201.3 MiB` vault) isolated cluster capture, verification, restore, and 57-table reconciliation timings |
| **Frontend Regression Suite** | `npm test` | **53 passed, 0 failed** (`15` files, `15.33s`) | Full Vitest UI, auth flow, PDF/KaTeX security, IndexedDB archive & dashboard tests |
| **TypeScript & Production Bundle** | `npm run typecheck && npm run build` | **Passed** (`exit 0`) | `tsc -b` + Vite `8.4.1` production bundle (`3281` modules transformed) |
| **OpenAPI & Generated Types Sync** | `python scripts/generate_storage_types.py --check` & `test_openapi_ts_compatibility.py` | **Passed** (`exit 0`) | `docs/backend/openapi.v1.json` matches app routes (`GET /api/v1/backup/status` added; `POST /api/v1/backup/{export,restore}` remain `501`) |
| **Alembic Schema Consistency** | `alembic -x target=test current` & `alembic -x target=test check` | **Passed** (`0006 (head)`, zero drift) | Same as Phase 2.6; zero new tables/migrations added |

---

## 2. Phase 2.7 Recovery, Failure-Injection & Concurrency Matrix

Executed cleanly across four dedicated test modules (`15` test items total in `test_backup_*.py`, all `PASSED`):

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
  - Confirms retention NEVER deletes pinned backups, NEVER deletes failed/unverified backups awaiting investigation, refuses pruning when `last_backup_failed=True`, refuses deleting backups missing secondary copy when `require_secondary_copy=True`, preserves unrecognized external folders, and enforces the minimum floor of `>= 1` usable verified backup.

### 2.4 Restoration, Target Protection, Historical Schema & Full E2E DR Rehearsal (`test_backup_restore_and_dr_rehearsal.py` — 3 cases)

- **`test_full_end_to_end_disaster_recovery_rehearsal`:**
  - Launches disposable source PostgreSQL 18 cluster `A` + vault + owner account + leaked pre-backup session cookie + rich domain entities (KaTeX math note + revision, typed custom DB values, duplicate logical attachments sharing one physical file, trashed attachment) -> captures encrypted backup -> verifies -> copies & verifies on secondary -> **destroys original cluster `A` and source vault completely**.
  - Launches completely fresh replacement PostgreSQL 18 cluster `B` + clean empty vault -> restores from secondary -> confirms exact 57-table pre-normalization cryptographic reconciliation (`verifiedTables=57`), security normalization revoking historical `owner_sessions` (`disaster_recovery_session_revocation` audit event), post-normalization reconciliation (`53` non-auth + `4` auth-normalized tables), least-privilege `siriusos_app` schema restrictions, **cluster restart persistence**, rejection of old pre-backup session cookie (`401`), owner `/api/v1/auth/unlock` login with original password, full domain + attachment SHA-256 readback, Trash visibility, and functional new backup capture on the recovered cluster!
- **`test_restore_preflight_protects_dev_occupied_and_corrupted_targets`:**
  - Refuses default `dev` target (`127.0.0.1:5435/siriusos`), system DBs (`postgres`), active storage paths, occupied non-empty PostgreSQL schemas, non-empty target storage directories, insufficient disk headroom (`BackupPreflightError`), and incompatible PG major requirement.
- **`test_historical_0004_restore_and_selective_recovery_and_reconciliation_mismatch`:**
  - Restores an authentic Alembic revision `0004` cluster dump, confirms exact `0004` schema state pre-upgrade, upgrades cleanly to `0006` + `alembic check` cleanly, captures `0006` encrypted backup, verifies `selective-export` for both `note` and `attachment` (JSON + binary readback) inside an ephemeral DB without polluting primary clusters, tests interrupted mid-object restore cleanup, and confirms `reconcile_restored_database()` catches deliberate silent single-row field modification (`BackupReconciliationError`).

---

## 3. Measured Performance & Resource Benchmarks (`backup_benchmark.py`)

Measured on Windows 11 (`AMD Ryzen 5 5600H`, `12` logical processors, `13.86 GiB` physical RAM, local SSD, disposable PostgreSQL 18.4 clusters, PyCA AES-256-GCM 1 MiB chunked streaming):

| Metric | Small (`50` notes, `50` tasks, `3` x 128 KiB PDFs, `6` attach) | Medium (`500` notes, `500` tasks, `8` x 4 MiB PDFs, `24` attach) | Large (`1500` notes, `1500` tasks, `8` x 24 MiB PDFs, `24` attach) |
|---|---|---|---|
| **Database Size** (`pg_database_size`) | `11,409,087 B` (`10.88 MiB`) | `12,023,487 B` (`11.47 MiB`) | `13,203,135 B` (`12.59 MiB`) |
| **Vault Size** (unique objects on disk) | `394,794 B` (`385.5 KiB`) | `33,558,656 B` (`32.00 MiB`) | `201,330,832 B` (`192.00 MiB`) |
| **Final Encrypted Backup Size** | `655,018 B` (`639.7 KiB`) | `33,897,873 B` (`32.33 MiB`) | `201,828,753 B` (`192.48 MiB`) |
| **Maintenance Window (`publish.lock`)** | `1,062.15 ms` | `1,228.29 ms` | `1,304.25 ms` |
| **`pg_dump -Fc -Z 6` Duration** | `327.70 ms` | `371.73 ms` | `349.55 ms` |
| **Object Streaming + Encrypt Duration** | `41.95 ms` | `242.10 ms` | `901.95 ms` |
| **Metadata/Dump Encryption Duration** | `37.54 ms` | `38.42 ms` | `38.54 ms` |
| **In-Staging Pre-Publish Verification** | `143.43 ms` | `284.96 ms` | `763.91 ms` |
| **Total Backup Creation Time** | **`1,438.68 ms`** | **`1,933.39 ms`** | **`3,159.33 ms`** |
| **Standalone `verify_backup_set()`** | `129.84 ms` | `211.17 ms` | `758.74 ms` |
| **`pg_restore` Duration** | `706.68 ms` | `668.32 ms` | `861.02 ms` |
| **File Decrypt + Verify + Restore** | `141.81 ms` | `363.12 ms` | `1,295.97 ms` |
| **57-Table Reconcile + Norm + Storage Verify** | `1,354.26 ms` | `1,472.03 ms` | `1,808.15 ms` |
| **Total Isolated Restore Time** | **`2,868.53 ms`** | **`3,374.68 ms`** | **`5,348.40 ms`** |
| **Peak Python Traced Memory (Backup / Restore)** | `4.40 MiB` / `5.23 MiB` | `7.91 MiB` / `5.21 MiB` | `7.90 MiB` / `5.21 MiB` |
| **Peak Process Working Set (`K32GetProcessMemoryInfo`)** | `188.71 MiB` | `201.69 MiB` | `408.37 MiB` |
| **Disk Delta After Backup** | `600 KiB` | `29.65 MiB` | `192.60 MiB` |

*Observations:* Peak Python traced heap during backup stayed at `~7.9 MiB` across both the `32 MiB` medium and `192 MiB` large encrypted backups, demonstrating O(1) bounded chunk streaming. Full isolated restore + cryptographic 57-table reconciliation completed in `5.35s` on the large profile, remaining well inside the proposed `< 60 minute` local medium-workspace RTO target (excluding cold replacement OS/PostgreSQL installation). Notice that browser IndexedDB migration archive capacities (~128 MiB binary ceiling / 240 MiB archive ceiling documented in Phase 2.5/2.6) remain distinct and tighter than backend Phase 2.7 backup limits.

---

## 4. Static Security, Dependency Audit & Repository Gate

| Check | Command | Result | Limitations & Notes |
|---|---|---|---|
| **Security Gate Suite** | `python scripts/test_security_gate.py` | **18/18 passed** (`exit 0`) | Covers clean/rename/delete/binary/index/working/candidate/history/ignored/branch/tag/allowed-path/dist/invalid/missing/skipped/interrupted/unexpected |
| **Git Tracked Exclusions** | `git ls-files -ci --exclude-standard` | **Clean** (empty output) | Confirms `.local/`, `*.senc`, `*.bkey`, `backup-catalog.json`, etc. untracked |
| **Python Dependency Audit** | `uvx pip-audit --path backend/.venv/Lib/site-packages` | **0 known vulns** (`exit 0`, upgraded `cryptography` to `51.0.1`) | Skips unpublished editable workspace packages `siriusos-backend (0.2.0)` and `siriusos-database (0.1.0)` |
| **JavaScript Dependency Audit** | `npm audit --json` | **0 vulns** (`389` deps, `exit 0`) | Clean across prod/dev/optional/peer graphs |
| **Bandit Static Analysis** | `uvx bandit -q -r backend/app -f json` | **0 High, 3 Medium (pre-existing), 13 Low** (`30,212` LOC) | **0 Medium/High issues in Phase 2.7 code**; all 13 Low are `B404`/`B603` fixed-arg `shell=False` subprocess calls (`pg_dump`/`pg_restore`/`alembic`/`git`/`powershell`) |
| **Mandatory Secret & Artifact Gate** | `powershell -ExecutionPolicy Bypass -File scripts\verify_repo_security.ps1` | **Verified cleanly post-docs** | See [`PHASE_2_7_REVIEW.md`](PHASE_2_7_REVIEW.md) for final post-doc execution result |
