# Migration test evidence

## Verification environment

December 13, 2026 on phase2-backend, based on d22ddaa. Synthetic IndexedDB, temporary private filesystem roots and isolated PostgreSQL only. Development was unreachable on 5435 and was left offline. The last observed development revision was 0004. The test database on 5436 reported 0006 at head with no model drift. No historical migration changed.

From the repository root, use exclusive test-cluster access and run the following commands. The final run also used a fresh temporary pytest base directory outside Git and filtered output to aggregate metrics and test identifiers.

```powershell
npm run typecheck
npm run build
npm test
npm audit --json
uvx pip-audit --path backend/.venv/Lib/site-packages --progress-spinner off
uvx bandit -q -r backend/app -f json
$env:SIRIUSOS_USE_TEST_DB = '1'
$env:RUN_STORAGE_BROWSER = '1'
$env:RUN_STORAGE_RESOURCES = '1'
$env:RUN_STORAGE_BENCH = '1'
$env:RUN_WORKSPACE_E2E = '1'
$env:RUN_MIGRATION_LARGE = '1'
Set-Location backend
& .\.venv\Scripts\python.exe -m alembic -x target=test current
& .\.venv\Scripts\python.exe -m alembic -x target=test check
& .\.venv\Scripts\python.exe tests/migration_rehearsal.py
& .\.venv\Scripts\python.exe -m pytest -q -s --tb=short
Set-Location ..
git diff --check
powershell -ExecutionPolicy Bypass -File C:\SiriusOS\scripts\verify_repo_security.ps1
```

TypeScript and production build passed. Vitest passed 52 tests across 15 files. npm reported zero vulnerabilities. pip-audit reported no known vulnerabilities among auditable packages and skipped two unpublished packages. The disposable PostgreSQL upgrade, dump and restore rehearsal passed, including preservation of synthetic owner authentication, sessions and attachment references.

The first backend run passed 90 tests and failed the multi-dataset latency and concurrency benchmark. The abbreviated output did not establish which assertion failed. A subsequent run passed 96 tests with one warning in 433.33 seconds. Thresholds were unchanged. Neither run included all final cleanup and rollback checks.

## Scope of the migration probes

- Chromium saves the mixed fixture through IndexedDB, creates two logical attachments with identical PDF bytes, detects a source preference change, restores the source preference and verifies a fresh-context recovery. The fixture spans all 16 workspace arrays. The source includes a parent hierarchy, backlink, revision, raw LaTeX, milestone, recurrence, dependency, archived goal, deleted task, learning history, competency, calendar link, pins, scratchpad, review and a false checkbox. It samples the [inventory](INDEXEDDB_MIGRATION_MAPPING.md). The supplemental tests also import sparse schema 0 and 1 archives with nested collections, tags and preferences into PostgreSQL and check the original parent UUID directly.
- Authenticated FastAPI TestClient requests exercise the explicitly mounted ZIP preview and execution routes with real persistence, including unauthenticated, CSRF and stale-plan rejection. Normal OpenAPI compatibility is checked by test_openapi_ts_compatibility.py. A separate Uvicorn process retrieves the note relationship and PDF bytes after PostgreSQL restart. The browser-to-API handoff uses a temporary file.
- A subprocess exits with code 73 before preparation, at ingestion finalization, after publication before metadata commit, at graph entry, within relationship insertion, at reconciliation return, after the first successful commit before delivery, and during rollback. The harness retries the same archive. Relational writes are atomic. Prepared files may survive. The killed process is the migration worker. The service restart is a separate check.
- Independent database connections exercise coordinator exclusion and attempted execution, rollback, mutating inspection and physical deletion. The overlap test holds the worker lock directly. It does not race two full browser uploads.
- Readback probes change a scalar, remove a record, replace a UUID, break a parent relationship, alter a timestamp, change reading progress and corrupt a file without changing its length. They assert discrepancy categories. Finalization calls the same verifier before committing. The expected projection shares the import mapping.
- Rollback after a subsequent saved view is refused. After removing only that synthetic edit, rollback checks owner and session IDs and retention of the shared physical object. An occupied logical destination is blocked before import. Merging and selective rollback into populated workspaces are outside the supported execution path.

## Additional live recovery evidence

With RUN_STORAGE_BROWSER and SIRIUSOS_USE_TEST_DB set to 1 in the backend shell, run the following separately with exclusive test-cluster access.

```powershell
& .\.venv\Scripts\python.exe -m pytest -q --tb=short tests/migration_live_recovery.py
```

The final supplemental run passed seven tests in 45.47 seconds, including two sparse legacy imports. The test-only Uvicorn process pauses at an actual PostgreSQL note insert. A second authenticated execution request is refused and a separate connection sees no uncommitted attachments. Restarting PostgreSQL interrupts the first transaction. A later retry is stopped by killing Uvicorn inside the write. A third process changes the note title inside the transaction to exercise rejection before commit. A fourth resumes the preparing ledger and completes with no readback discrepancies. The same fixture checks that an insufficient staging budget blocks preflight and that preview leaves publication and the run ledger untouched. Four archive checks reject path traversal, compressed entries, symlinks and oversized structured entries.

The first large-file regression passed 94 tests and failed both browser migration variants. A focused reproduction identified the staging cutoff after two real process deaths. The corrected migration reservation accounts for the known incoming byte count against the configured staging maximum. A focused large-file retry passed in 51.24 seconds. Normal upload slot limits remain unchanged. Retained fragments still consume space and require the existing reviewed maintenance procedure.

## Measurements and static analysis

Each final migration case supplied 21 top-level records across 16 collections, plus preferences, children and joins. Two logical PDFs shared one 50,332,521-byte object. The archive occupied 50,344,505 bytes.

| Scenario | Browser export ms | ZIP validation ms | Repeated object preparation ms | Preview ms | Execution interval ms |
|---|---:|---:|---:|---:|---:|
| Confirmed HTTP import | 525 | 83 | 550 | 535 | 1740 |
| Lost response and retry | 510 | 79 | 564 | 542 | 6762 |

These are single local samples. Preparation reuses bytes from the interruption probes. Both execution intervals include the stale-plan check. The second also includes a CLI preview and a worker process exiting after commit. They are different workloads. Neither represents sustained throughput.

Bandit exited 1 with three medium findings. B104 at config.py lines 344 and 348 identifies literal wildcard addresses used to reject unsafe production origin and host settings. B608 at migration_rehearsal.py line 47 identifies dynamic SQL for the workspace fingerprint. Table names come from a fixed internal list and ordering keys from SQLAlchemy model metadata. No archive field supplies SQL identifiers. Findings remain visible and were reviewed without suppressions.

## Final regression and repository checks

The final full backend run passed 96 tests with one warning in 490.44 seconds. No failures or skips were reported. Its nested browser suite passed 14 checks in 1.8 minutes. These include the storage and workspace workflows. The 96 include migration, authentication, API, schema and OpenAPI contract tests. The separate live recovery file is explicitly invoked and excluded from that count.

The parent pytest process reached a sampled Windows peak working set of 493,662,208 bytes across the full suite. This excludes child processes, browser memory and PostgreSQL. Each migration test directory contained 201,348,013 logical file bytes after rollback, including the archive and interrupted staging parts. This is neither peak filesystem usage nor allocated disk blocks. Hard links can refer to shared physical bytes.

Git diff whitespace validation passed. Gitleaks 8.30.1 reported zero leaks across 15 commits reachable from 8 local refs and HEAD, actual index blobs, tracked working files, untracked candidates and production build artifacts. The gate found zero ignored files tracked, matched all 25 ignored path classes and retained all 11 legitimate asset checks. Git and Docker exclusions cover private migration directories, named backup and migration ZIPs, local storage, staging, authentication artifacts and development configuration. An arbitrarily renamed private file may evade path exclusions. Keep private material outside the checkout. No scanner rules changed.
