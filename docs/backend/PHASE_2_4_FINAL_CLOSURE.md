# Engineering closure through Phase 2.4

## Verification outcome · 12 December 2026

All 80 backend cases passed in 363.41 seconds with all optional storage, benchmark and browser checks enabled. Zero failures or skips. The storage-focused run also passed all six cases in 169.86 seconds, including all 14 Chromium workflows. Frontend unit tests passed 50/50. The real Gitleaks 8.30.1 gate returned 0 with zero findings across 13 locally reachable commits, seven refs plus HEAD, actual index blobs, public working files and the production build. All 22 sensitive path classes were ignored and all 11 required asset classes remained trackable. The preceding 79/80 run exposed an ambiguous accessible-name match in a browser test. Requiring the exact authenticated control fixed that test and preserved its server-side revocation assertions.

The implementation is ready for Product Owner review through Phase 2.4. The final change inventory is 42 modified tracked files and six new files, all unstaged. The new files are the migration rehearsal, scanner regressions, host inspection script, storage DTO generator, generated TypeScript declarations and this report. Development remains at its owner-controlled revision. Actual volume encryption and any later deployment require host-specific verification.

## Repository and scope

Review baseline was a clean `phase2-backend` at `6b33403`. Corrections and their regression tests are in the working tree. The ordinary workspace still uses IndexedDB. Authentication and persistent file storage use FastAPI, PostgreSQL and the private filesystem. The Phase 2.5 migration and subsequent roadmap phases require separate owner approval. The [API traceability matrix](API_TRACEABILITY_MATRIX.md) and [Phase 2.4 review](PHASE_2_4_REVIEW.md) describe the implemented surfaces.

## Defect register and verification matrix

| Area | Severity and finding | Correction and evidence |
|---|---|---|
| Staged data and generated assets | High. Reading the worktree missed divergent staged bytes. Optional build scanning allowed an incomplete gate. | Read index blobs through Git, separately scan candidate files and require the production build. Eighteen scanner scenarios exercised clean, contaminated, incomplete and skipped runs. |
| Session restoration and logout | High. Storage exceptions could erase the local indication of an unconfirmed logout. Retrying with a replacement session could affect the wrong session. | Check storage availability before restoration, persist a lock marker and address revocation by the original public session identifier. The identifier grants no access. Browser cases cover reloads, peer tabs, cookie replay, storage exceptions and replacement sessions. |
| Full and partial file delivery | High. Byte length alone missed same-length object corruption on range delivery. | Hash the same open file descriptor under a bounded reader slot before serving a body or conditional response. Tests alter a synthetic PDF without changing its size, exercise HTTP and maintenance verification, and restore known-good bytes. |
| Optimistic concurrency | High. Optional preconditions on child mutations and missing checks on Trash operations admitted unversioned writes. | Require the observed version and check it within the transaction. Regression workflows supply versions from returned entities. Missing, stale and contradictory preconditions use the documented HTTP status codes. |
| Blocking work and error disclosure | Medium. Permanent deletion included synchronous database and filesystem work on an async route. Database exceptions could include bound parameters. | Move deletion to a synchronous worker route and enable SQLAlchemy parameter hiding. |
| Upgrade integrity | High for a populated 0001 database. Adding a required CSRF nonce could fail on existing sessions. | Backfill distinct random nonces in the migration transaction before enforcing the constraint. A disposable PostgreSQL cluster upgraded from populated 0001 and 0004 to 0006 and retained owner, session and attachment relationships. |
| API contracts | Medium drift risk. Storage client DTOs were maintained independently. | Generate six storage interfaces from OpenAPI. Live schema comparison, generator drift check and TypeScript compilation passed. |
| Repository hygiene | Low. The tracked baseline includes a file named `s`. | Inspection classified it as a diffstat artifact. It remains part of the reviewed baseline. |
| Host controls | Operational dependency. Host ACLs and disk encryption govern access to stored bytes. | Private synthetic root, objects, runtime, staging, maintenance, quarantine and OS temporary directory had zero allow entries for the broad groups inspected. Defender and real-time protection were enabled. BitLocker status requires an elevated host check. |

## Security and recovery evidence

The isolated integration suite exercises owner authentication, origin validation, session-bound CSRF, rate limits, private API routes, concurrency, body limits, quarantine, deduplication, shared-object retention, maintenance and restart recovery. Content verification adds a full sequential read for each range request. The application trusts the operating system to protect the vault from local writers. Type validation and quarantine do not provide an antivirus verdict. Filesystem publication and PostgreSQL commit use a recoverable protocol across two stores. Operators should review reconciliation findings before approving cleanup. See the [storage security model](FILE_STORAGE_SECURITY_MODEL.md) and [operations guide](FILE_STORAGE_OPERATIONS.md).

The test database on port 5436 reached 0006 with 57 mapped tables and no model drift. A read-only inspection of development on 5435 reported 0004. In the disposable rehearsal, a forced 0006 DDL collision rolled back to 0005. Removing the synthetic collision allowed a retry to 0006. The runtime role could read the resulting records and lacked schema CREATE privileges. The operations guide describes the separate owner decision to upgrade development.

## Performance and restart evidence

Local loopback HTTP timings below are medians in milliseconds for five measured transfers after warm-up. Download includes time to first body chunk. At 8 MiB the measured median throughput was 41.2 MiB/s up and 107.9 MiB/s down.

| Payload | Client hash | Upload | Metadata | First chunk | Download | 4 KiB range | Duplicate upload |
|---|---:|---:|---:|---:|---:|---:|---:|
| 64 KiB | 0.05 | 47.66 | 9.11 | 10.85 | 11.17 | 10.69 | 41.09 |
| 1 MiB | 0.56 | 63.79 | 7.81 | 9.88 | 15.41 | 11.20 | 52.00 |
| 8 MiB | 4.56 | 194.20 | 10.44 | 18.99 | 74.15 | 20.34 | 176.92 |

Two concurrent 50,332,178-byte PDFs uploaded in 1.31 and 1.43 seconds. Six verified 64 KiB ranges took 50.7â€“78.3 ms. Sampled Uvicorn working set rose from 118,452,224 to 172,064,768 bytes. Observed staging peaked at 100,664,356 bytes. These local samples support sizing only for this workload. PDF.js displayed the first page in 402 ms initially, 317 ms after application restart and 362 ms after database restart. Each run used five byte ranges.

A second near-limit run sampled CPU and database activity while serving the uploads and ranges. Uploads took 1.16 and 1.26 seconds, and all six range requests succeeded in 52.9–74.0 ms. The server averaged 1.19 CPU cores over the sampling window. All 67 HTTP health probes completed, with maximum observed latency of 134.4 ms. PostgreSQL showed six runtime-role connections across those samples, including the measurement connection. The service working set peaked at 172,290,048 bytes. Verification of 157,680,676 physical bytes took 1.885 seconds, and reconciliation dry run took 1.958 seconds, including CLI startup.

## Reproducing the reviewed checks

- Build with `npm run build`, then run `npm run typecheck` and the Vitest suite. The production build contained 183 assets, zero injected environment canary values and zero source maps. All 50 Vitest cases across 14 files passed.
- Run `python scripts/generate_storage_types.py --check` and the backend OpenAPI compatibility test. The export describes 123 paths and 180 operations.
- From the backend directory run `.\.venv\Scripts\python.exe tests/migration_rehearsal.py` for the throwaway cluster rehearsal. For the full pytest suite use exclusive test-cluster access and set `SIRIUSOS_USE_TEST_DB`, `RUN_STORAGE_BROWSER`, `RUN_STORAGE_RESOURCES`, `RUN_STORAGE_BENCH` and `RUN_WORKSPACE_E2E` to 1. Run `.\.venv\Scripts\python.exe -m pytest -q`.
- Run `python scripts/test_security_gate.py` followed by `powershell -ExecutionPolicy Bypass -File C:\SiriusOS\scripts\verify_repo_security.ps1`. Coverage includes locally reachable history. Deployment review must use a full clone and a fresh build.
- The recorded npm and pip audits found zero known third-party vulnerabilities. Pip could not match two local distributions to published packages. Bandit reported two B104 findings in production validation code that rejects wildcard host or origin settings.
- Chromium coverage includes workspace navigation, notes, PDF rendering and persistence, tasks, projects, ZIP export and import, responsive layouts, knowledge graph, dashboard, scratchpad and offline logout. These are representative synthetic workflows. They do not establish support for every browser or every interaction.

## Owner handoff

Review the unstaged implementation and test changes on the feature branch. Private checkpoints remain under ignored storage. Before using a real vault, inspect the intended account's effective permissions and confirm host encryption on the actual volume. Before advancing development from 0004, preserve a recoverable copy and follow the migration decision in the [operations guide](FILE_STORAGE_OPERATIONS.md). Phase approval, publication and development migration are separate owner decisions.

### Windows operator commands

Run `npm test` at the repository root for frontend tests. The [operations guide](FILE_STORAGE_OPERATIONS.md) gives the commands for starting PostgreSQL, FastAPI and Vite, checking the schema, exercising the browser against a synthetic owner, checking vault readiness, verifying content and running reconciliation in dry-run mode. For a local change inventory use `git status --short --branch`, `git diff --stat`, `git diff --cached --stat` and `git diff --check`. Review file contents privately.

For an owner-approved development upgrade, first stop application writes and select an existing access-controlled directory outside the repository on protected storage. In a fresh PowerShell window with PostgreSQL 18 tools on PATH, use the following for the default development database. Supply the migrator password at the interactive prompt. Keep the dump and any matching private vault copy together under owner control. A database dump alone cannot restore file bytes or browser IndexedDB.

```powershell
$recoveryDir = Read-Host 'Existing private recovery directory outside the repository'
if (-not (Test-Path -LiteralPath $recoveryDir -PathType Container)) { throw 'Missing recovery directory' }
$archive = Join-Path $recoveryDir ("siriusos-pre-upgrade-" + [guid]::NewGuid() + ".dump")
pg_dump -h 127.0.0.1 -p 5435 -U siriusos_migrator -d siriusos -W -Fc -f $archive
if ($LASTEXITCODE) { throw 'Database dump failed' }
pg_restore --list $archive | Out-Null
if ($LASTEXITCODE) { throw 'Archive catalog unreadable' }
```

The disposable rehearsal checks archive creation and catalog readability. A successful catalog check alone cannot establish a complete restore. Before upgrading a populated development system, confirm recoverability on private disposable infrastructure. A failed migration should leave the previous revision visible. Inspect it using `alembic current`, address the cause privately and retry only after reviewing the failure. Avoid resetting the development database.
