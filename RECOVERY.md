# SiriusOS — Complete Recovery & Archival Guide

**Archival date:** 2026-12-23
**Repository URL:** https://github.com/Rohitk69992/siriusOS
**Recommended / Latest development branch:** `phase4-production-deployment` (source commit `d1b84cada5b538cf29bcaf7db6dd3d4371dac9e5`, `PRODUCTION ENGINEERING VERIFIED`)
**Other preserved branches & tags:**
- `main`: `d598952f3ef96109c63b29d426fb3045b22dfc6d` (docs at `cb239077d109bf9d0ff5bd6806ac4c9996b11869`)
- `phase3-ui-redesign`: `d14bae465d477fa15559a160e44f0ed863f82db4` (local `b0392e074302a7fac0673f94d80eeb58e3e76d52` is an ancestor of both `phase3-ui-redesign` and `phase4-production-deployment`)
- `phase2-backend`: `bd882c315dd79219a8c635002f52268ec0f2c432`
- Tag: `v0.1.0-frontend` -> `2ab5a8ea89fd5d5d7755a110056c99c304b90ff8`
**Recovery script:** [`scripts/recover_siriusos.ps1`](scripts/recover_siriusos.ps1) (PowerShell 5.1 & 7+, non-destructive, idempotent)

> Existing `README.md` is preserved unchanged. No secrets, keys, `.env` files, or private workspace data are stored in Git.

## 1. Current Implementation State

- **Completed:** Frontend workspace (React + Vite + TypeScript + TipTap + Radix + TanStack Query), FastAPI backend (owner auth, CSRF, session hardening, PostgreSQL 18 persistence, Alembic revision `0006`, AES-256-GCM encrypted backup/restore CLI), and Phase 4 production Docker/Caddy/compose scaffolding (`phase4-production-deployment`).
- **Pending:**
  - Resolve 1 failing frontend test (`src/features/auth/__tests__/authFlows.test.tsx`, first-time setup flow; 60 passed / 1 failed on clean build).
  - **Upload all 6 revision-`0006` encrypted backup sets + `backup-catalog.json` + object vault to approved off-device storage.**
  - **Separate `backup.bkey` from backup storage on Google Drive!**
  - Perform an isolated live PostgreSQL 18 restoration rehearsal (`app.cli.backup restore`) on a fresh target instance.

## 2. Encrypted Backup Verification Results (2026-12-23)

All **6** local encrypted backups in `SiriusOS-Backups/backups/` were **cryptographically decrypted and integrity-verified read-only** using `SiriusOS-Keys/backup.bkey` (`keyId: eb862571b78ac7ce`, AES-256-GCM, HKDF-SHA256) via `app.domains.backup.engine.verify_backup_set`:

| Backup ID | Type | Alembic Rev | Objects | Bytes | Manifest SHA-256 | Decryption Check |
|---|---|---|---|---|---|---|
| `bkp-20261214T084408Z-cd1dc7eb` | `pre_migration` | `0006` | 0 | 244,781 | Match | **OK (`ok: true`)** |
| `bkp-20261214T091921Z-6fe4d2b0` | `pre_migration` | `0006` | 0 | 245,405 | Match | **OK (`ok: true`)** |
| `bkp-20261214T103759Z-9202957f` | `pre_personal_migration` | `0006` | 0 | 245,721 | Match | **OK (`ok: true`)** |
| `bkp-20261214T105154Z-41f3a03b` | `manual` | `0006` | 2 | 2,723,886 | Match | **OK (`ok: true`)** |
| `bkp-20261214T111129Z-704b3ab7` | `manual` | `0006` | 2 | 2,725,644 | Match | **OK (`ok: true`)** |
| **`bkp-20261214T112842Z-68b1e80c`** | **`manual` (LATEST COMPLETE)** | **`0006`** | **6** | **16,137,060** | **Match** | **OK (`ok: true`)** |

**Latest complete backup coverage (`bkp-20261214T112842Z-68b1e80c`, captured `2026-12-14T11:28:42Z`):**
- PostgreSQL 18.4 (`pg_dump 18.4`), **57 tables**, **114 rows**, **411 dump catalog entries**, exported snapshot consistency strategy.
- DB dump plaintext SHA-256: `52ac1c6b22b21db1b7e574567d565b2fea7449eb7f7c4b8ea95c2355c3001f42`.
- File vault: **6/6** objects in local `SiriusOS-Data/objects/` (all dated `2026-12-14 16:10–16:50` IST) are confirmed present inside `bkp-20261214T112842Z-68b1e80c`.
- Metadata included: `application.json`, `recovery-inventory.json`, `roles.json`, `schema.json`.
- Note: Local PostgreSQL clusters (`5435`, `5436`) were **stopped** during archival; live post-Dec-14 DB mutations (if any) were not queried.

> **CRITICAL GOOGLE DRIVE GAP & SECURITY WARNING:**
> The existing Google Drive `SiriusOS Backups` folder (`1I7qDH00GIx0zwkBnovFvu2GZfDW49B5P`) currently contains **only** the older `hist0004-20261214T063844Z-4a5e21b5` historical backup (same as `Downloads\SiriusOS Backups (2).zip`). It is **MISSING all 6 revision-`0006` backups** (including `bkp-20261214T112842Z-68b1e80c`). Additionally, `SiriusOS-Keys/backup.bkey` is currently stored inside the **same** Drive folder as the encrypted backups — move `backup.bkey` to separate encrypted key escrow (e.g., password manager / offline encrypted USB) before relying on cloud storage.

## 3. Required Configuration Key Names (`.local/siriusos.env` — Never Commit Values)

Supply privately in `<REPO_ROOT>\.local\siriusos.env`:
`SIRIUSOS_DB_HOST`, `SIRIUSOS_DB_PORT`, `SIRIUSOS_DB_NAME`, `SIRIUSOS_DB_MIGRATION_USER`, `SIRIUSOS_DB_MIGRATION_PASSWORD`, `SIRIUSOS_DB_APP_USER`, `SIRIUSOS_DB_APP_PASSWORD`, `SIRIUSOS_TEST_DB_HOST`, `SIRIUSOS_TEST_DB_PORT`, `SIRIUSOS_TEST_DB_NAME`, `SIRIUSOS_TEST_DB_MIGRATION_USER`, `SIRIUSOS_TEST_DB_MIGRATION_PASSWORD`, `SIRIUSOS_TEST_DB_APP_USER`, `SIRIUSOS_TEST_DB_APP_PASSWORD`, `SIRIUSOS_STORAGE_ROOT`, `SIRIUSOS_BACKUP_ROOT`, `SIRIUSOS_BACKUP_KEY_FILE`, `SIRIUSOS_CSRF_SECRET_KEY`, `SIRIUSOS_ENVIRONMENT`, `SIRIUSOS_USE_TEST_DB`, `SIRIUSOS_WORKSPACE_MODE`, `SIRIUSOS_APPROVED_SNAPSHOT`.

## 4. Software Requirements

Windows 10/11, PowerShell 5.1 or 7.2+, Git for Windows, Python 3.11 (`py -3.11`), Node.js LTS (24.x audited) + npm, PostgreSQL 18 (`psql`, `pg_restore`, `pg_dump`). Dev cluster port `5435` (`siriusos`); isolated test cluster port `5436` (`siriusos_test`).

## 5. Fresh Windows Recovery & Restoration Sequence

```powershell
$TargetDir = Read-Host "Parent directory"
git clone --branch phase4-production-deployment https://github.com/Rohitk69992/siriusOS.git (Join-Path $TargetDir "siriusOS")
Set-Location (Join-Path $TargetDir "siriusOS")

# 1. Check prerequisites and backup envelope SHA-256 (read-only)
.\scripts\recover_siriusos.ps1 -Mode Check -BackupRoot "<RESTORED_BACKUPS_DIR>" -KeyFile "<ESCROWED_BACKUP_BKEY>" -EnvFile "<PRIVATE_ENV_FILE>"

# 2. Bootstrap dependencies (explicitly opt-in)
.\scripts\recover_siriusos.ps1 -Mode Bootstrap -ApproveInstall

# 3. Verify decryption of latest complete backup (from backend\)
Set-Location backend
.\.venv\Scripts\python.exe -m app.cli.backup verify bkp-20261214T112842Z-68b1e80c `
    --backup-root "<RESTORED_BACKUPS_DIR>" --key-file "<ESCROWED_BACKUP_BKEY>" --environment development

# 4. Non-destructive restore into a NEW EMPTY PostgreSQL 18 database & vault directory
.\.venv\Scripts\python.exe -m app.cli.backup restore bkp-20261214T112842Z-68b1e80c `
    --backup-root "<RESTORED_BACKUPS_DIR>" --key-file "<ESCROWED_BACKUP_BKEY>" `
    --target-db-host 127.0.0.1 --target-db-port 5436 --target-db-name "siriusos_rehearsal_restore" `
    --create-target-db --target-storage-root "<NEW_EMPTY_VAULT_DIR>" --target-env test `
    --verify-app-smoke --report-out "<NEW_REPORT_JSON>"
```

## 6. Testing, Startup & Next Development Task

```powershell
# Frontend (repo root)
npm test
npm run build

# Backend (disposable test DB only; never point at owner DB!)
Set-Location backend
$env:SIRIUSOS_USE_TEST_DB = "1"
.\.venv\Scripts\python.exe -m pytest -q

# Integrated local startup
Set-Location ..
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/local_integration.ps1 -Action start
Invoke-RestMethod http://127.0.0.1:8417/api/v1/health
```

- **Next task:** Fix `authFlows.test.tsx` first-time setup test, perform isolated restore verification against a fresh PostgreSQL 18 instance, and finalize `phase4-production-deployment` deployment checklist.
- **Verification status (2026-12-23):** **VERIFIED:** all 6 encrypted backup manifests + AES-256-GCM decryption (`ok: true`), 6/6 file vault coverage, `phase4-production-deployment` `RECOVERY.md` + `scripts/recover_siriusos.ps1` pushed. **NOT EXECUTED:** live PostgreSQL 18 isolated DB restore, off-device upload of the 6 rev-0006 sets, key escrow separation.
