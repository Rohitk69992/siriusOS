# SiriusOS Engineering & Security Guardrails

This file defines mandatory repository hygiene and engineering verification standards for SiriusOS across all active and future development phases.

## 1. Repository & Secret Hygiene (Permanent Policy)
- The GitHub repository (`Rohitk69992/siriusOS`) must be treated as **publicly readable** across all tracked files, branches, tags, and historical commits.
- **Never track or print:** real passwords, Argon2id owner hashes, PostgreSQL credentials, `.env` / `.local/` secrets, session tokens, bootstrap tokens, CSRF secrets, SSH/TLS private keys, PostgreSQL data volumes, workspace backups, uploaded PDFs, or real user workspace exports/notes/logs.
- **Mandatory check before any phase review or manual Git push:**
  ```powershell
  powershell -ExecutionPolicy Bypass -File C:\SiriusOS\scripts\verify_repo_security.ps1
  ```

## 2. Database & Personal Data Isolation
- Never run test suites against the development database (`dev`, port `5435`). All automated backend tests must target the isolated test PostgreSQL cluster (`SIRIUSOS_USE_TEST_DB=1`, port `5436`) or throwaway databases.
- Never reset or overwrite the owner's `dev` database or IndexedDB workspace state.
- Runtime FastAPI services connect strictly via least-privilege DML role `siriusos_app`; schema DDL runs strictly via `siriusos_migrator` in Alembic migrations.

## 3. API & Concurrency Invariants
- Every private `/api/v1/*` route must depend on `require_api_owner` (fail closed with `401`).
- Every state-changing route (`POST`, `PUT`, `PATCH`, `DELETE`) must enforce origin validation and session-bound HMAC `X-CSRF-Token`.
- Versioned mutations must enforce atomic optimistic concurrency preconditions (`If-Match` -> `412`, `expectedVersion` -> `409`, missing precondition -> `428`, contradictory preconditions -> `422`).
- Request-body size enforcement must stream incrementally and must not buffer arbitrarily large payloads in middleware before authentication or media-type verification.
- Phase 2.4 file upload/download endpoints must enforce authentication, CSRF, streaming bounds, magic-byte validation, and quarantine isolation without enabling unauthenticated or full-memory buffering paths.

## 4. Approval & Git Boundaries
- Do not proceed into subsequent roadmap phases (2.5 IndexedDB Migration, 2.6 Performance/Indexing, 2.7 Backup/Restore, 2.8 Integration, 3.0 Production) without explicit Product Owner approval.
- Do not auto-commit, force-push, rewrite Git history, or modify `main` without explicit authorization.

## Storage verification
Use disposable test roots outside Git. Run the [storage checks](docs/backend/FILE_STORAGE_OPERATIONS.md) with exclusive test-cluster access. Keep quarantine, reports and traces private. Review dry-run findings before explicit cleanup.

## Closure evidence
Build the production frontend before the mandatory security gate. Run `python scripts/test_security_gate.py` after changing scanner logic. Verify index blobs, working files, deployment artifacts and every locally reachable ref. Run browser storage-failure and same-length corruption tests after changes to session restoration or content delivery. Keep engineering checkpoints under ignored `.local/engineering/`.

## Phase 2.5 migration safety

Use the [migration rehearsal](docs/backend/MIGRATION_OPERATIONS.md) with isolated PostgreSQL and disposable browser contexts. Check the source fingerprint and rehearse recovery before import. Preserve the original IndexedDB profile and all existing owner credentials. Personal migration requires separate explicit authorization. Keep ZIP files, dump files, run reports and browser traces outside the repository. Run the migration integration tests after changes to mapping, publication or recovery.

## Phase 2.7 backup and recovery safety

Use the [operations runbook](docs/backend/BACKUP_OPERATIONS_AND_DR_RUNBOOK.md) with isolated targets (`SIRIUSOS_USE_TEST_DB=1` and external disposable directories). Never run destructive restoration tests against PostgreSQL `dev` (port `5435`), commit or stage `*.senc`/`*.bkey`/`backup-catalog.json`/`backup-attempts.json`/`disposable-recovery-targets.json`/`scheduler-state.json`/`.siriusos-backup-dest.json`, or activate persistent scheduled owner backup tasks without explicit authorization. Create a pinned `pre_migration` backup and verify it before any authorized schema upgrade.

## Phase 2.8 integration safety

Use [isolated integration operations](docs/backend/LOCAL_FULL_STACK_OPERATIONS.md) with exclusive test-cluster access and disposable Chromium profiles. Use a private root outside Git for archives, profiles, vaults and reports. A successful rehearsal does not authorize a genuine source freeze, schema upgrade, import, activation or pruning. Keep the rehearsal CLI and API test-only. Preserve the original profile and recovery sets. Do not open a frozen source with a writer or replace newer server data with an earlier export.
