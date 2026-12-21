# SiriusOS Backup Operations, Retention, Scheduling & Disaster Recovery Runbook

## Phase 2.8 integration

When secondary copies are required, retention verifies the secondary encrypted sets for all retained usable points and all deletion candidates against their primary manifest identities before deleting anything. Both destinations remain locked. A catalog entry alone is insufficient.

**Status:** All commands verified against [`backend/app/cli/backup.py`](../../backend/app/cli/backup.py) and [`scripts/backup_scheduler.ps1`](../../scripts/backup_scheduler.ps1) on Windows 11 using isolated synthetic environments.

> [!CAUTION]
> **Owner Authorization Gate (Milestones B & C):** No real owner backup destination, encryption key, or persistent Windows Task Scheduler task has been configured or activated automatically. Execute the commands below only after selecting private external paths outside `C:\SiriusOS` and provisioning your own secrets cleanly inside `.local\siriusos.env` (or passing isolated flags/environment variables).

---

## 1. Configuration Reference

Template variables are defined in [`infrastructure/env.example`](../../infrastructure/env.example) and validated by `AppSecuritySettings` in [`backend/app/core/config.py`](../../backend/app/core/config.py):

| Variable | Default | Purpose |
|---|---|---|
| `SIRIUSOS_BACKUP_ROOT` | `None` | Primary local backup destination root outside `C:\SiriusOS`, `storage_root`, and PostgreSQL data dirs |
| `SIRIUSOS_BACKUP_SECONDARY_ROOT` | `None` | Optional physical secondary / removable drive destination (not auto-created if disconnected) |
| `SIRIUSOS_BACKUP_SECONDARY_MARKER_ID` | `None` | Optional UUID pinning the exact expected `.siriusos-backup-dest.json` `destinationId` of the removable drive |
| `SIRIUSOS_BACKUP_KEY_FILE` | `None` | Path to external 256-bit `*.bkey` file (`siriusos-backup-key-v1`), stored separately from backup destinations |
| `SIRIUSOS_BACKUP_REQUIRE_ENCRYPTION` | `True` | Fails closed unless valid encryption credentials are provided (or `--unencrypted` is passed explicitly) |
| `SIRIUSOS_BACKUP_RETENTION_DAILY` | `7` | Daily recovery point tier count (`>= 1`) |
| `SIRIUSOS_BACKUP_RETENTION_WEEKLY` | `4` | ISO weekly recovery point tier count (`>= 0`) |
| `SIRIUSOS_BACKUP_RETENTION_MONTHLY` | `6` | Calendar monthly recovery point tier count (`>= 0`) |
| `SIRIUSOS_BACKUP_MIN_FREE_BYTES` | `536870912` (512 MiB) | Minimum destination free-space headroom required above captured unique objects + 64 MiB buffer |
| `SIRIUSOS_BACKUP_COPY_BUFFER_BYTES` | `1048576` (1 MiB) | Bounded streaming hash/encrypt/copy chunk size (`64 KiB`–`16 MiB`) |
| `SIRIUSOS_BACKUP_PG_TIMEOUT_SECONDS` | `300` | Bounded subprocess timeout for `pg_dump` and `pg_restore` |

### Owner Read-Only Diagnostics Endpoint

When the FastAPI server is running cleanly, an authenticated owner session can inspect redacted backup health via `GET /api/v1/backup/status` (`BackupDiagnosticsResponse` camelCase schema in [`backend/app/api/v1/backup_status.py`](../../backend/app/api/v1/backup_status.py)). No credentials, paths, or private file names are returned.

---

## 2. Owner-Controlled Operational Commands (Windows PowerShell)

Run Python CLI commands from `C:\SiriusOS\backend` (`$Py = "C:\SiriusOS\backend\.venv\Scripts\python.exe"`), using private paths outside `C:\SiriusOS`. Replace `<PRIMARY_ROOT>`, `<SECONDARY_ROOT>`, `<KEY_DIR>`, and `<BACKUP_ID>` with your private choices.

### Step 1–2: Configure Primary & Secondary Destinations

```powershell
# 1. Initialize the primary local backup destination outside Git & storage_root
& C:\SiriusOS\backend\.venv\Scripts\python.exe -m app.cli backup init-destination `
  --root "D:\SiriusOS-Backups\primary" --role primary --environment development

# 2. Initialize a separate removable/secondary backup destination (note printed destinationId)
& C:\SiriusOS\backend\.venv\Scripts\python.exe -m app.cli backup init-destination `
  --root "E:\SiriusOS-Backups\secondary" --role secondary --environment development
```

Set `SIRIUSOS_BACKUP_ROOT=D:\SiriusOS-Backups\primary`, `SIRIUSOS_BACKUP_SECONDARY_ROOT=E:\SiriusOS-Backups\secondary`, and optionally `SIRIUSOS_BACKUP_SECONDARY_MARKER_ID=<destinationId>` in `.local\siriusos.env` (never committed).

### Step 3–4: Establish Secure Encryption & Recovery-Key Availability

```powershell
# 3. Generate a 256-bit keyfile outside Git AND outside backup destinations (keep an offline/printed copy separately!)
& C:\SiriusOS\backend\.venv\Scripts\python.exe -m app.cli backup generate-key `
  --out-file "C:\Users\$env:USERNAME\.siriusos-secrets\siriusos-backup.bkey"

# 4. Inspect redacted key/destination availability via backup status (after setting SIRIUSOS_BACKUP_KEY_FILE)
& C:\SiriusOS\backend\.venv\Scripts\python.exe -m app.cli backup status
```

> [!WARNING]
> Retain your `.bkey` file (or high-entropy `>= 12`-character passphrase when using `--prompt-passphrase` / `--passphrase-env`) **independently from both the primary and secondary backup drives**. Losing all copies of the key makes encrypted recovery points permanently undecryptable.

### Step 5–6: Verify Source Database Identity & Storage Permissions

```powershell
# 5. Confirm source DB revision & target mode (development 5435 vs isolated test 5436)
Set-Location C:\SiriusOS\backend
.\.venv\Scripts\python.exe -m alembic -x target=dev current

# 6. Verify source File Vault integrity prior to first operational capture
.\.venv\Scripts\python.exe -m app.cli storage verify-integrity
.\.venv\Scripts\python.exe -m app.cli storage check
```

### Step 7–11: Manual Backup, Status, Listing, Verification & Secondary Transfer

```powershell
Set-Location C:\SiriusOS\backend

# 7. Create a consistent encrypted recovery point (pre-change or manual)
.\.venv\Scripts\python.exe -m app.cli backup create --target dev --type manual `
  --note "Baseline pre-change recovery point"

# (Alternative passphrase mode without storing a keyfile on disk:)
# .\.venv\Scripts\python.exe -m app.cli backup create --target dev --type manual --prompt-passphrase

# 8. Check redacted backup health, recovery-point age & distinct-media indicator
.\.venv\Scripts\python.exe -m app.cli backup status

# 9. List available recovery points (pass --rebuild-catalog if catalog JSON was missing or DB was lost)
.\.venv\Scripts\python.exe -m app.cli backup list
.\.venv\Scripts\python.exe -m app.cli backup list --rebuild-catalog

# 10. Independently verify manifest, pg_restore --list catalog & every encrypted object byte-by-byte
.\.venv\Scripts\python.exe -m app.cli backup verify <BACKUP_ID>
.\.venv\Scripts\python.exe -m app.cli backup verify --all

# 11. Copy & independently verify an encrypted backup onto the secondary destination
.\.venv\Scripts\python.exe -m app.cli backup transfer <BACKUP_ID>
```

### Step 12–14: Automated Scheduling (Windows & Linux)

```powershell
Set-Location C:\SiriusOS

# 12a. Preview exact Task Scheduler configuration non-destructively (safe read-only inspection)
powershell -ExecutionPolicy Bypass -File scripts\backup_scheduler.ps1 -Action show-commands -Target dev -At 03:00

# 12b. Register and activate the daily Windows Task Scheduler job (OWNER AUTHORIZATION REQUIRED)
powershell -ExecutionPolicy Bypass -File scripts\backup_scheduler.ps1 `
  -Action install -TaskName SiriusOS-Backup-Daily -Target dev -At 03:00 -ApplyRetention -ConfirmInstall

# 13. Inspect scheduled task state, last run time, exit code & missed runs
powershell -ExecutionPolicy Bypass -File scripts\backup_scheduler.ps1 -Action status -TaskName SiriusOS-Backup-Daily

# 14. Disable or cleanly remove the scheduled task
powershell -ExecutionPolicy Bypass -File scripts\backup_scheduler.ps1 -Action disable -TaskName SiriusOS-Backup-Daily
powershell -ExecutionPolicy Bypass -File scripts\backup_scheduler.ps1 -Action enable -TaskName SiriusOS-Backup-Daily
powershell -ExecutionPolicy Bypass -File scripts\backup_scheduler.ps1 -Action remove -TaskName SiriusOS-Backup-Daily
```

Scheduler behavior guarantees:

- Uses `-StartWhenAvailable` so missed overnight runs (laptop asleep/off at `03:00`) execute once power returns; `-MultipleInstances IgnoreNew` + `FileLock(backup.lock)` guarantee overlapping runs fail cleanly rather than corrupting staging.
- Durable `runtime/scheduler-state.json` records `lastAttemptAt`, `lastSuccessAt`, `lastStatus`, `missedScheduleDetected` (threshold `> 1.25 * interval_hours`), and `interruptedPreviousRun`.
- **Future Linux Deployment Templates:** Ready-made hardened units live at [`infrastructure/systemd/siriusos-backup.service`](../../infrastructure/systemd/siriusos-backup.service) and [`infrastructure/systemd/siriusos-backup.timer`](../../infrastructure/systemd/siriusos-backup.timer) (`OnCalendar=*-*-* 03:00:00`, `Persistent=true`, `ProtectSystem=strict`, `NoNewPrivileges=yes`).

### Step 15–16: Retention Policy, Preview & Pinning

```powershell
Set-Location C:\SiriusOS\backend

# 15. Non-destructive GFS retention preview (default 7 daily, 4 weekly, 6 monthly; never deletes automatically)
.\.venv\Scripts\python.exe -m app.cli backup retention preview

# 16. Pin a critical pre-migration or milestone backup so retention never prunes it
.\.venv\Scripts\python.exe -m app.cli backup pin <BACKUP_ID>
# .\.venv\Scripts\python.exe -m app.cli backup unpin <BACKUP_ID>

# Apply pruning explicitly: requires recovery credentials (--key-file / passphrase or SIRIUSOS_BACKUP_KEY_FILE),
# freshly verifies retained points & >= 1 restore-verified floor, enforces backup-attempts.json failure guard,
# and verifies live secondary media when --require-secondary-copy is supplied
.\.venv\Scripts\python.exe -m app.cli backup retention apply --confirm-prune
# Or enforcing live verified secondary copy check before pruning:
# .\.venv\Scripts\python.exe -m app.cli backup retention apply --confirm-prune `
#   --require-secondary-copy --secondary-root "E:\SiriusOS-Backups\secondary"
```

Safeguards: automated and manual pruning share identical protection (`catalog/backup-attempts.json` + fresh `verify_backup_set()` + `restoreVerified >= 1` floor + Level 1->2 `destination_lock()`). Pruning fails closed when the latest attempt failed/interrupted, when recovery credentials are unavailable (`BackupCryptoError`), when a retained recovery point fails fresh verification, or when `--require-secondary-copy` cannot reach or verify live secondary media. Pinned backups, unverified/failed sets, and unrecognized directories are always preserved.

### Step 17–19: Isolated Restore, Verification & Selective Record Recovery

```powershell
Set-Location C:\SiriusOS\backend

# 17-18. Restore into a fresh new/empty isolated database + empty storage root with full 57-table reconciliation & smoke test
# (Pass --register-disposable-target only in isolated test environments where future --drop-existing-isolated-db reuse is desired)
$env:SIRIUSOS_RESTORE_MIGRATION_PASSWORD = "<ISOLATED_MIGRATOR_PASSWORD>"
$env:SIRIUSOS_RESTORE_APP_PASSWORD       = "<ISOLATED_APP_PASSWORD>"
$env:SIRIUSOS_RESTORE_ADMIN_PASSWORD     = "<POSTGRES_SUPERUSER_PASSWORD>"

.\.venv\Scripts\python.exe -m app.cli backup restore <BACKUP_ID> `
  --target-db-host 127.0.0.1 --target-db-port 5436 `
  --target-db-name siriusos_rehearsal --create-target-db `
  --target-storage-root "D:\SiriusOS-Restore-Test\vault" `
  --target-env test --verify-app-smoke `
  --report-out "D:\SiriusOS-Restore-Test\restore-report.json"

# 19. Selective single-record recovery (isolated ephemeral restore -> clean JSON + binary export)
.\.venv\Scripts\python.exe -m app.cli backup selective-export <BACKUP_ID> `
  --entity-type note --entity-id <ENTITY_UUID> `
  --out-dir "D:\SiriusOS-Restore-Test\selective-note-export" `
  --target-db-port 5436 --admin-user postgres
```

> [!NOTE]
> **Selective Recovery Boundaries:** `selective-export` supports `note` (with `note_revisions`, `note_links`, and linked `attachments` binaries), `resource`, `task`, `project`, and `attachment` (with binary payload). It intentionally does **not** splice rows directly into an active database—review exported JSON, regenerate/resolve ID conflicts if re-importing via authenticated API or controlled Phase 2.8 tools, and upload exported files through `Storage`/attachments API so deduplication and integrity checks run normally.

### Step 20–21: Pre-Change Recovery Workflow & Future Authorized Operational Restore

**Mandatory sequence before any high-risk schema migration (`0004` -> `0006` on `dev`), upgrade, or Phase 2.8 migration:**

1. Verify source storage: `python -m app.cli storage verify-integrity`.
2. Create a pinned recovery point: `python -m app.cli backup create --target dev --type pre_migration --pin --note "Before schema upgrade"`.
3. Verify it: `python -m app.cli backup verify <BACKUP_ID>` and transfer to secondary storage: `python -m app.cli backup transfer <BACKUP_ID>`.
4. Obtain owner confirmation, run the migration (`alembic -x target=dev upgrade head`), run `alembic -x target=dev check`, and smoke-test `/api/v1/health`.

**Future Supervised Recovery Into a Production / Operational Cutover (Destructive Overwrite Disabled in Phase 2.7):** Ordinary restore CLI execution is strictly non-destructive during Phase 2.7 (`allow_operational_target` and `confirm_target_db` are rejected fail-closed by `restore_backup()`, and occupied databases without verified two-factor SiriusOS disposable provenance cannot be dropped or modified). For future authorized operational recovery: first back up the existing operational state if readable, stop application workers, restore and reconcile the target backup into a **clean newly provisioned PostgreSQL database and fresh storage directory** first, complete `--verify-app-smoke`, obtain explicit owner approval, and only then repoint application configuration with the prior state retained for rollback.

---

## 3. Replacement-Machine Reconstruction Procedure

*Scope note: All automated and live end-to-end disaster recovery testing in Phase 2.7 executed on Windows 11 with PostgreSQL 18. Linux `systemd` units are provided cleanly and documented, while full Linux host execution remains unverified until Linux deployment.*

```mermaid
flowchart TD
    S1["1. Obtain source code (git clone / release commit) & verify clean deps<br/>Node 24 + Python 3.11 + uv + PostgreSQL 18"] --> S2["2. Retrieve offline backup key (*.bkey / passphrase)<br/>+ external verified encrypted backup set"]
    S2 --> S3["3. Configure new .local/siriusos.env<br/>(fresh CSRF secret + DB passwords; set SIRIUSOS_BACKUP_*)"]
    S3 --> S4["4. Verify backup set before touching DB:<br/>python -m app.cli backup verify &lt;BACKUP_ID&gt;"]
    S4 --> S5["5. Provision clean empty PG 18 cluster & private storage root;<br/>run restore --create-target-db (--upgrade-to-head if older backup)"]
    S5 --> S6["6. Verify 57-table reconciliation = ok, activeSessions == 0,<br/>Storage.verify_integrity() clean"]
    S6 --> S7["7. Start FastAPI + Frontend build;<br/>unlock owner account using preserved Argon2id credentials"]
    S7 --> S8["8. Initialize fresh local backup destination & schedule;<br/>take baseline post-recovery backup"]
```

### Step-by-Step Replacement Checklist

1. **Install Prerequisites:** Install PostgreSQL 18 (`pg_dump`, `pg_restore`, `psql`), Python 3.11+, `uv`, Node.js 24+, and clone `https://github.com/Rohitk69992/siriusOS.git` checking out the commit matching `application.json` (or current compatible release). Install backend/frontend dependencies (`uv sync` / `npm ci` + `npm run build`).
2. **Retrieve Secret Materials Kept Off-Repo:** Recover your `.bkey` backup encryption keyfile (or passphrase) and prepare fresh database credentials (`siriusos_migrator`, `siriusos_app`, `postgres` admin) plus a newly generated `SIRIUSOS_CSRF_SECRET_KEY`.
3. **Mount Secondary / Off-Site Backup Media & Verify Before Restore:** Point `SIRIUSOS_BACKUP_ROOT` at the local copy (or pass `--backup-root` directly to the mounted recovery drive) and run:
   ```powershell
   & C:\SiriusOS\backend\.venv\Scripts\python.exe -m app.cli backup list --rebuild-catalog --backup-root "<RECOVERY_DEST>"
   & C:\SiriusOS\backend\.venv\Scripts\python.exe -m app.cli backup verify <BACKUP_ID> --backup-root "<RECOVERY_DEST>" --key-file "<PATH_TO_BKEY>"
   ```
4. **Restore Into Clean Database & Private Vault:** Provision fresh empty storage and database targets (with `--upgrade-to-head` if reconstructing from a supported historical revision `0001`–`0005` onto newer app code):
   ```powershell
   $env:SIRIUSOS_RESTORE_MIGRATION_PASSWORD = "<NEW_MIGRATOR_PW>"
   $env:SIRIUSOS_RESTORE_APP_PASSWORD       = "<NEW_APP_PW>"
   $env:SIRIUSOS_RESTORE_ADMIN_PASSWORD     = "<NEW_PG_ADMIN_PW>"
   & C:\SiriusOS\backend\.venv\Scripts\python.exe -m app.cli backup restore <BACKUP_ID> `
     --backup-root "<RECOVERY_DEST>" --key-file "<PATH_TO_BKEY>" `
     --target-db-host 127.0.0.1 --target-db-port 5435 `
     --target-db-name siriusos_recovered --create-target-db `
     --target-storage-root "<NEW_PRIVATE_VAULT>" --target-env development `
     --verify-app-smoke --report-out "<TEMP_OUT>\dr-report.json"
   ```
5. **Confirm Security State & Start Application:** Verify `dr-report.json` reports `"exactReconciliation": {"ok": true, ...}`, `"revokedSessions": >=0`, `"postNormalizationReconciliation": {"ok": true, ...}`, and `"appSmoke": {"healthOk": true, "staleSessionRejected": ...}`. Start FastAPI (`uvicorn app.main:app`) against the recovered database/storage and sign in cleanly with your original owner password (your Argon2id hash was preserved; all old sessions were invalidated).
6. **Re-Establish Backups:** Initialize a new primary backup root (`init-destination`), verify `backup create` succeeds on the replacement host, copy onto a secondary volume, and re-enable Task Scheduler (`backup_scheduler.ps1 -Action install ... -ConfirmInstall`).

---

## Emergency Recovery Checklist (Quick Reference)

- [ ] **DO NOT** run `reset`, overwrite `.bkey`, or force-write to damaged storage before copying forensic state.
- [ ] **Check Browser Boundary:** If workspace is still on pre-2.8 IndexedDB, locate the latest browser `.zip` export cleanly separately from server dumps.
- [ ] **Locate & Re-index Media:** Attach external recovery drive -> `python -m app.cli backup list --rebuild-catalog --backup-root <PATH>`.
- [ ] **Authenticate & Verify Archive:** Run `verify <BACKUP_ID>` using external keyfile/passphrase before attempting restore.
- [ ] **Restore Isolated First:** Always restore into a clean new DB + new storage root and inspect `exactReconciliation.ok` and `Storage.verify_integrity()` clean status.
- [ ] **Confirm Stale Sessions Revoked:** Ensure `--no-revoke-sessions` was **not** passed so leaked pre-incident session cookies return `401`.

## Activated server recovery

A successful restore preserves historical authority evidence. For authority-bound backups (`server` or `server-review`), `--verify-app-smoke` refuses accidental `legacy` startup, verifies un-reassigned `server` startup fails closed against the replacement target (`--approved-snapshot <sha256>`), and reports separate restoration and replacement-isolation stages (`recoveryStages`). After fencing all prior writers and running [replacement review and reassignment](MIGRATION_RECOVERY_AND_ROLLBACK.md) on the isolated target, verify full replacement server-mode startup and attachment readback via `python -m app.cli.backup verify-replacement-smoke`. On Windows hosts, run `infrastructure\manage_local_pg.ps1 -Action verify-acl -Mode dev` and `scripts\inspect_storage_host.ps1 -StorageRoot <VAULT> -PostgresDataDir <PGDATA>` to verify private runtime ACLs (`broadItems=0`). Keep writers and schedulers stopped across restore and reassignment. Preserve the pinned points and the independent copy. Do not bypass destination locks, recovery-floor checks, recent failure protection or per-candidate secondary verification. A successful reassignment does not authorize pruning.
