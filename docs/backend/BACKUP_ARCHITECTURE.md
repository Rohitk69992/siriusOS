# SiriusOS Backup and Disaster Recovery Architecture

**Status:** Phase 2.7 implemented and verified in isolated synthetic environments (`siriusos_test`, ephemeral PostgreSQL 18 clusters, and isolated test backup destinations). Genuine owner destination configuration, encryption credential provisioning, automated Task Scheduler activation, and personal data backup remain under explicit owner control.

This document establishes the backup architecture, dual-authority workspace boundaries (IndexedDB vs. PostgreSQL), complete authoritative data inventory, recovery objectives, 3-2-1 storage design, database-and-filesystem consistency protocol, publication lifecycle, and durable backup catalog for SiriusOS.

---

## 1. Recovery Boundary: IndexedDB vs. Server Authority

Until Phase 2.8 completes the controlled workspace cutover, the normal frontend prototype persists the user's live workspace in browser-local **IndexedDB** (`siriusos-db`), while the backend protects server-side **PostgreSQL + Private File Vault** state.

| Layer | Current Role | Primary Backup Mechanism | Authority & Coverage |
|---|---|---|---|
| **Browser Workspace (IndexedDB)** | Active workspace for the normal UI until Phase 2.8 | Owner-controlled browser ZIP export (**Storage & Backup → Download Full Backup (.zip)**, schema `siriusos-migration` / `zip` v1) | Holds local records, preferences, and local file blobs (`blobs` object store, 50 MiB/file cap; archive memory limits documented in [`PROTOTYPE_STORAGE.md`](../PROTOTYPE_STORAGE.md) and [`MIGRATION_OPERATIONS.md`](MIGRATION_OPERATIONS.md)) |
| **Server Workspace (PostgreSQL + Private Vault)** | Authoritative backend API store + migration rehearsal/target store | **Phase 2.7 Consistent Backup Engine** (`python -m app.cli backup`) capturing `pg_dump -Fc` + content-addressed objects under `storage_root` | Holds all 57 PostgreSQL ORM domain/auth/storage/migration tables plus deduplicated SHA-256 physical file objects |

> [!IMPORTANT]
> **Critical Operational Boundary:** Because the backend cannot read a closed browser's local IndexedDB storage without explicit browser export or migration, backing up PostgreSQL before Phase 2.8 cutover does **not** automatically capture unmigrated browser-local IndexedDB notes or uploads. Owners must retain independent browser ZIP backups alongside server recovery points, verify archive completeness (never truncating oversized exports), and keep both separate until Phase 2.8 completes and reconciles migration.

---

## 2. Authoritative Data Inventory

Every recoverable component is derived from the authoritative SQLAlchemy schema (`backend/app/models/*.py`, Alembic revision `0006`) and Private File Storage layout ([`FILE_STORAGE_ARCHITECTURE.md`](FILE_STORAGE_ARCHITECTURE.md)).

### 2.1 Structured PostgreSQL Data (`57` ORM Tables + `alembic_version`)

| Domain Group | Authoritative Tables | Recovery Behavior & Special Notes |
|---|---|---|
| **Core Workspace & Ownership** | `owners`, `workspace_preferences`, `workspace_entities`, `pinned_items`, `tags`, `collections` | Preserves single-owner Argon2id password hash, `credential_version`, UI/workspace preferences, global entity registry, pins, tags, and hierarchy |
| **Auth, Sessions & Security Audit** | `owner_sessions`, `owner_bootstrap_tokens`, `login_attempts`, `auth_rate_limit_buckets`, `security_events`, `api_idempotency_keys` | Captured verbatim in backups; disaster-recovery restore revokes active `owner_sessions` and `owner_bootstrap_tokens` and records `disaster_recovery_session_revocation` in `security_events` |
| **Notes & Knowledge** | `notes`, `note_revisions`, `note_links`, `note_tags`, `resources`, `resource_tags`, `inbox_items` | Preserves rich-text/KaTeX note bodies, revision snapshots, wiki-links, web bookmarks, and PostgreSQL generated stored `notes.search_vector` column |
| **Planning & Execution** | `projects`, `project_milestones`, `project_experiments`, `project_logs`, `tasks`, `task_subtasks`, `task_dependencies`, `task_tags`, `calendar_events`, `focus_sessions`, `activity_records` | Preserves dependency DAGs, recurring task rules, calendar schedules, and focus history |
| **Goals & Reflections** | `goals`, `goal_milestones`, `goal_projects`, `goal_learning_tracks`, `review_reflections` | Preserves goal linkages to both projects and learning tracks, milestones, and weekly/monthly reflections |
| **Learning OS** | `learning_tracks`, `learning_track_prerequisites`, `learning_modules`, `learning_topics`, `learning_activities`, `learning_sessions`, `learning_revision_attempts`, `learning_practice_questions` | Preserves track prerequisites, `L0`-`L5` competency ratings, practice items, and spaced-repetition revision logs |
| **Custom Databases** | `custom_databases`, `custom_database_properties`, `custom_database_records`, `custom_database_record_values`, `custom_database_views` | Preserves typed property schemas, EAV cell values, record optimistic `version` counters, and saved views |
| **Cross-Entity & Saved Views** | `entity_relations`, `saved_custom_views` | Preserves typed cross-module graph edges (`entity_relations`) and filtered views |
| **Private File Vault & Attachments** | `file_objects`, `attachments`, `attachment_tags`, `storage_upload_reservations`, `storage_quarantine_records` | Links logical `attachments` to content-addressed `file_objects` (preserving N:1 deduplication). Active reservations are expired during recovery normalization |
| **Migration & Backup Metadata** | `workspace_import_logs`, `workspace_backup_metadata`, `alembic_version` | Preserves Phase 2.5 migration ledger and exact Alembic schema revision marker (`0006` at head) |

### 2.2 Physical Filesystem Vault (`SIRIUSOS_STORAGE_ROOT`)

| Storage Category | Layout / Path | Backup Policy | Justification |
|---|---|---|---|
| **Published Authoritative Objects** | `objects/<hh>/<hh>/<sha256>` (plus `file_objects` rows in DB) | **Backed up & SHA-256 verified** (`objects/aa/bb/<sha256>(.senc)`) | Required to fulfill published attachments, soft-deleted recoverable attachments, and deduplicated content objects |
| **Soft-Deleted / Pending-Deletion Objects** | Still referenced or marked `pending_deletion` during snapshot | **Protected via deletion hold & captured if in snapshot** | Prevents torn metadata where DB references a binary whose unlink races backup copy |
| **Active Staging Uploads** | `staging/*.part` & active reservations | **Excluded** from backup set | Uncommitted transient multipart uploads; restored database marks stale `active` reservations `expired` |
| **Quarantined Files** | `quarantine/` | **Excluded** from backup set (`storage_quarantine_records` metadata preserved in DB) | Rejected/corrupted upload artifacts are isolated by storage design and are not authoritative knowledge assets |
| **Runtime Locks & Temp Files** | `runtime/*.lock`, `.pgdump-*.tmp` | **Excluded** | Host-local runtime coordination locks regenerated on startup |

### 2.3 Application, Cluster & Secret Inventory (Excluded from Public Git)

- **Code & Schema Compatibility:** Git commit SHA (captured in `metadata/application.json`), Alembic revision (`0006` head; backward restore supported across `0001`–`0006`), PostgreSQL major version (`18+`), extensions (`pgcrypto`, `plpgsql`), triggers (`trg_*_touch`), and `sirius_*` PL/pgSQL helpers.
- **Cluster-Level Roles (`metadata/roles.json`):** Documents non-secret role attributes and least-privilege grants (`siriusos_migrator` schema owner vs. `siriusos_app` runtime DML role). Password hashes (`pg_authid`) are deliberately omitted from logical dumps and restored targets provision role credentials separately via restricted environment configuration.
- **Externalized Secrets (Never in Backups, Never in Git):** `.local/siriusos.env` (DB passwords, `SIRIUSOS_CSRF_SECRET_KEY`), backup encryption keyfiles (`*.bkey` / passphrases), and owner recovery passphrases must be stored **separately** from the backup sets they protect.

---

## 3. Recovery Objectives, 3-2-1 Strategy & Strategy Selection

### 3.1 Proposed Initial Single-Owner Objectives

| Metric / Target | Initial Single-Owner Target | Verified Meaning & Measurement Caveat |
|---|---|---|
| **Local Scheduled Backup Interval** | Every `24 hours` (configurable) | Missed runs (`> 1.25 * expected_interval_hours`) are surfaced honestly (`missedScheduleDetected=true`); never fabricated as current |
| **Local RPO Target** | `<= 24 hours` | Applies only when scheduled runs execute cleanly; immediately before migrations/upgrades, an explicit pinned `pre_migration`/`pre_upgrade` backup narrows RPO to `0` |
| **Secondary / Off-Site RPO** | Last verified transfer timestamp | Independent of primary local RPO; depends on external drive connection or manual encrypted transfer cadence |
| **Target Medium-Workspace RTO** | `< 60 minutes` target window | Isolated restore + 57-table reconciliation of synthetic small/medium/large (201 MiB vault) workloads measured under `5 seconds` on local NVMe; cold replacement-machine OS/PostgreSQL setup adds human operator time (see [`BACKUP_TESTING_REPORT.md`](BACKUP_TESTING_REPORT.md)) |
| **Minimum Retention Floor** | `>= 1` verified recovery point always | Pruning refuses deletion of the last usable verified backup, pinned backups, or unrecognized files |

### 3.2 3-2-1 Strategy Compatibility (No Fake Compliance Claims)

SiriusOS enforces strict separation between **local primary storage**, **secondary physical destination**, and **off-site encrypted copies**:

1. Destinations carry `.siriusos-backup-dest.json` identity markers with UUID `destinationId`, `role` (`primary` or `secondary`), `environment`, and host `deviceId` (`os.stat().st_dev`).
2. `get_backup_diagnostics()` reports `distinctSecondaryDevice` only when primary and secondary paths resolve to distinct `st_dev` filesystem/volume identifiers—two folders on the same SSD are explicitly flagged as shared-device (`distinctSecondaryDevice = false`).
3. Cloud-synced folders (`OneDrive`, `Dropbox`, `Google Drive`, `iCloud`, etc.) are rejected unless explicitly approved, and `transfer_to_secondary` fails closed unless backups are encrypted (unless overridden via `--allow-unencrypted-secondary`) and re-verifies every transferred artifact before updating secondary tracking.
4. No external commercial cloud service is required or contacted automatically; owners transfer verified encrypted `backup-<id>` folders (and external `envelope`/`manifest.senc` assets) using any chosen offline/off-site transport while keeping encryption keys out of the transferred media.

### 3.3 Backup Format Trade-Off Evaluation

SiriusOS uses **consistent full PostgreSQL custom-format logical backups (`pg_dump -Fc -Z 6`) paired with content-addressed file-vault object captures**, rather than continuous WAL archiving / PITR or chained incremental snapshots:

- **Why full logical custom dumps:** For a private single-owner knowledge OS with multi-megabyte relational databases and deduplicated binary attachments, `pg_dump -Fc` + content-addressed objects captures in ~1.4–3.0s across synthetic profiles up to 201 MiB with zero dependency chains, straightforward major-version portability, and simple deletion safety.
- **Why WAL PITR is deferred/unclaimed:** PostgreSQL PITR restores only database WAL timestamps and cannot roll back an unlinked or replaced physical file directory to the identical microsecond without snapshot storage at the block layer. SiriusOS explicitly does not claim continuous point-in-time recovery.

---

## 4. Backup Architecture & Consistency Protocol

```mermaid
flowchart LR
    OP["CLI / Scheduler / Pre-Change Hook"] --> LOCK1["1. backup-catalog & FileLock (backup.lock)"]
    LOCK1 --> LOCK2["2. PG Advisory Try-Locks<br/>siriusos:backup:worker<br/>siriusos:migration:worker<br/>siriusos:backup:deletion_hold"]
    LOCK2 --> WIN["3. Short Quiesced Maintenance Window<br/>FileLock(publish.lock) + PG siriusos:library:publication"]
    WIN --> SNAP["4. REPEATABLE READ Snapshot<br/>schema + roles + 57-table inventory + pre_fo_digest"]
    SNAP --> DUMP["5. pg_dump -Fc -Z 6"]
    DUMP --> CHK["6. Post-Dump file_objects Digest Check"]
    CHK --> RELWIN["7. Release publish.lock & library:publication<br/>(deletion_hold & migration:worker stay held!)"]
    RELWIN --> VAULT["8. Verify & Stream Content-Addressed Objects<br/>(verify(path, sha256, size) -> .senc / plain)"]
    VAULT --> ENC["9. Encrypt Dump & Metadata -> Manifest & Envelope"]
    ENC --> VER["10. Full Pre-Publish verify_backup_set()"]
    VER --> PUB["11. os.replace(staging, backups/<id>) + fsync"]
    PUB --> CAT["12. Update Disk-Backed backup-catalog.json"]
```

### 4.1 Multi-Process Consistency Coordination

`app.domains.backup.engine.create_backup()` prevents DB-vs-filesystem torn backups (such as PostgreSQL referencing a binary unlinked before copy or uploaded mid-snapshot) across separate processes without inventing distributed protocols:

1. **Destination & Coordinator Locks:** Acquires non-overlapping `FileLock(dest.runtime_dir / "backup.lock")` and non-blocking PostgreSQL session advisory locks (`siriusos:backup:worker`, `siriusos:migration:worker`, and `siriusos:backup:deletion_hold`). Concurrent backup runs and active Phase 2.5 migrations immediately fail closed with `BackupConflictError`.
2. **Deletion Hold Enforcement:** `app.domains.storage.guard_physical_cleanup()` checks `pg_try_advisory_lock_shared(hashtext('siriusos:backup:deletion_hold'))` (in addition to `migration:worker`). While backup holds the exclusive `deletion_hold` lock across both the snapshot and physical object streaming phases, permanent storage deletion defers physical file unlinking (`finalizedDeletion` deferred cleanly, never dropping bytes referenced by an active capture).
3. **Bounded Quiesced Capture Window:** Acquires `FileLock(storage/runtime/publish.lock)` and `siriusos:library:publication`, runs a `REPEATABLE READ READ ONLY` transaction capturing all 57 table inventories and `file_objects` digest, runs `pg_dump -Fc -Z 6`, and verifies `file_objects` did not change (`post_fo_digest == pre_fo_digest`) before releasing `publish.lock`. Concurrent API writes wait briefly during the sub-second to ~1s window (`storage_timeout_seconds`) rather than racing object publication.

### 4.2 Atomic Publication Lifecycle & Failure Quarantine

```mermaid
stateDiagram-v2
    [*] --> created: Create private staging/<backup_id>
    created --> preparing: Validate locks & DB target
    preparing --> capturing_database: Capture 57-table inventory & pg_dump -Fc
    capturing_database --> capturing_objects: Stream & verify SHA-256 physical objects
    capturing_objects --> encrypting: Encrypt dump/objects/metadata (if configured)
    encrypting --> generating_manifest: Hash & write manifest + envelope
    generating_manifest --> verifying: Run full verify_backup_set() in staging
    verifying --> completed: Remove state.json & atomic os.replace to backups/<id>
    completed --> restore_verified: Isolated restore + 57-table reconciliation passes
    restore_verified --> expired: GFS retention eligible (confirmed prune)

    preparing --> failed: Lock/DB/destination error -> quarantine
    capturing_database --> failed: Dump failure/mismatch -> quarantine
    capturing_objects --> failed: Missing/corrupted object -> quarantine
    encrypting --> failed: Crypto error -> quarantine
    verifying --> failed: Integrity failure -> quarantine

    created --> interrupted: Process killed before completion
    capturing_database --> interrupted: Crash during dump
    capturing_objects --> interrupted: Crash during copy
    interrupted --> quarantined: Reconciled cleanly by next run/startup cleanup
```

- **Zero Partial Exposure:** Staging directories live under `<backup_root>/staging/<backup_id>`. Any failure moves the incomplete directory to `<backup_root>/quarantine/failed-<backup_id>` with transient `.pgdump-*.tmp` scrubbed; crashed runs left in `staging/` are marked `interrupted` and quarantined by `reconcile_interrupted_staging()` before the next backup begins.
- **No PostgreSQL SPOF for Catalog Discovery:** `backup-catalog.json` persists under `<backup_root>/catalog/` with atomic temp-write + `fsync` + `os.replace`. If the catalog file or original PostgreSQL server is lost, `rebuild_catalog()` reconstructs the complete inventory directly by scanning valid `backups/<id>/envelope.json` files on disk (`python -m app.cli backup list --rebuild-catalog`).
- **Restore Verification Distinction:** Creation integrity sets `verificationState = "verified"`, whereas `restoreVerified = true` and `lastRestoreVerifiedAt` are recorded only after a full isolated `restore_backup()` passes `Storage.verify_integrity()` and independent 57-table reconciliation.

---

## 5. Failure Model Summary

| Failure Scenario | Built-In Mitigation & Recovery Path |
|---|---|
| **Accidental Record Deletion** | `selective-export` restores the selected backup into an ephemeral isolated PostgreSQL database & vault, verifies integrity, exports the target JSON + dependencies + binaries cleanly without mutating live DB |
| **PostgreSQL Corruption or Failed Migration** | `pre_migration` pinned recovery point created before schema upgrade; restore into clean database at prior revision (`0001`–`0006`) before re-evaluating upgrade |
| **Physical File Vault Corruption (Incl. Same-Size Bitrot)** | Byte-by-byte SHA-256 verification during capture rejects corrupted source objects cleanly (`BackupIntegrityError`); restoring healthy backup rebuilds canonical `objects/aa/bb/<sha256>` tree |
| **Interrupted Backup / Power Loss** | Previous verified backups remain untouched in `backups/`; partial staging artifacts are isolated in `quarantine/` without polluting valid recovery points |
| **Interrupted Restoration** | `pg_restore --single-transaction --exit-on-error` rolls back partial DDL/DML; staged `.part` object files clean up via `finally` without creating half-written objects; target non-empty guard prevents blind reuse |
| **Disk Exhaustion or Missing External Drive** | Preflight calculates source unique-object size + safety reserve before capture; destination `.siriusos-backup-dest.json` prevents silently writing onto the OS disk when a drive is disconnected |
| **Total Laptop Loss / Replacement Machine** | Use secondary encrypted copy + externally stored keyfile/passphrase + [Replacement-Machine Reconstruction Runbook](BACKUP_OPERATIONS_AND_DR_RUNBOOK.md#replacement-machine-reconstruction-procedure) |
| **Loss of Backup Encryption Key** | Fails closed permanently (`BackupCryptoError`); backups cannot be unlocked without the keyfile or passphrase (`argon2id` + `AES-256-GCM`) |

See also: [`BACKUP_FORMAT_AND_SECURITY.md`](BACKUP_FORMAT_AND_SECURITY.md), [`BACKUP_OPERATIONS_AND_DR_RUNBOOK.md`](BACKUP_OPERATIONS_AND_DR_RUNBOOK.md), [`BACKUP_TESTING_REPORT.md`](BACKUP_TESTING_REPORT.md), [`PHASE_2_7_REVIEW.md`](PHASE_2_7_REVIEW.md).
