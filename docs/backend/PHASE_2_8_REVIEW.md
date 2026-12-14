# Phase 2.8 engineering review

December 13–14, 2026 · Milestone A only · No operational approval implied

## Scope and evidence

The checkout started clean on phase2-backend at a83eb745db9b3996a2d5cc71ff9d0ca0c10730bf. The owner-facing default originally paired FastAPI authentication with IndexedDB persistence. The default remains unchanged. An explicit server provider now writes to relational PostgreSQL and the private vault. Read the [module and endpoint map](FULL_STACK_INTEGRATION_ARCHITECTURE.md) and [operations and recovery procedure](LOCAL_FULL_STACK_OPERATIONS.md) together with this review. The isolated schema started at 0006. No historical revision, table, dependency or package lock was changed.

| Module | Frontend service | Backend integration | Persistence evidence | Result and scope |
| --- | --- | --- | --- | --- |
| Authentication | authApi, useAuthStore | Session cookies, CSRF, expiry and revocation | Real browser unlock, refresh, logout, offline logout and cross-tab regression | Legacy browser suite and isolated server sign-in passed |
| Resources, collections and tags | serverWorkspace | Knowledge endpoints | Collection creation, URL normalization, edit, duplicate conflict, trash and restore | Server browser resource workflow passed. Tag lifecycle also covered by domain tests |
| Notes and backlinks | NotesPage, NoteEditor | Notes and links | Wiki links, code, KaTeX insertion, save, reload | Browser workflow passed |
| Private files | DigitalLibraryPage, PdfViewerModal | Multipart, metadata, content and download | Actual two-page PDF.js rendering, page turns, progress and download. Range and corruption tests run separately | Browser and storage regression passed |
| Projects and tasks | serverWorkspace | Project and task records | Linked project, task, stage change, completion count | Browser workflow passed |
| Calendar, goals and focus | serverWorkspace | Planning and session APIs | Create and read back. Independent goal update followed by stale 412 | Browser provider checks passed |
| Learning | serverWorkspace | Track, study session and topic pages | Nested topics, session duration and ordered topic IDs | Browser provider and SQL tests passed |
| Databases | serverWorkspace | Database and record endpoints | Create and update all 11 cell types and compare server readback | Browser provider check passed |
| Search and graph | CommandPalette, KnowledgeGraphPage | Global search and bounded graph | Existing title returned by search and interactive graph rendered | Server browser check passed |
| Home, analytics and settings | Workspace hooks | Snapshot and preferences | Completion count and server settings. Aggregate results also have database tests | No claim of independent browser coverage of every widget |
| Storage and recovery | VaultStatus, offline CLI | Redacted diagnostics, encrypted backup and restore | Storage page, pinned recovery set, independent restore and retention refusal | Isolated tests only |

## Safety and failure handling

- The authentication layer remains authoritative. Private endpoints retain their existing owner and origin/CSRF checks. No credentials are included in public build configuration. A target mismatch or unavailable backend stops server access.
- The server provider clears cache state on session change and cancels outstanding reads. Explicit lock clears drafts. On session expiry, a temporary in-memory copy is available to the same owner after reauthentication for up to five minutes from expiry. It is shown as text, never interpreted as HTML or silently resubmitted. Closing or reloading loses it.
- PostgreSQL versions protect conflicting updates. The browser exercise observed HTTP 412 for a stale goal. A network failure on a keyed write can replay once using the same key. Unkeyed mutations require inspecting the server before another submission.
- A private migration requires a verified frozen archive and an empty, healthy target. Approval includes the complete archive hash, exact source fingerprint, origin, target, recovery inventory, schema and vault. The CLI compares a fresh inventory with a pinned encrypted recovery point whose restore succeeded. It rejects occupied targets and preserves the existing owner. The rehearsal CLI and API remain isolated.
- The migration worker reuses the existing import log and publication transaction. Separate verification reads the committed data and physical objects. Activation uses a separate receipt and approval. Retention locks both destinations and validates encrypted candidate copies as well as retained copies before any deletion.
- No real origin, personal records, passwords, owner hashes, development database contents, keys, schedules or recovery sets were inspected or changed. Genuine backup configuration, schema readiness, source capacity and source compatibility are unknown. Do not infer operational readiness from synthetic results.

## Measurements

These are local observations from disposable fixtures under variable Windows load. Browser figures are one Playwright wall-clock sample per step, including navigation, waits, parsing and rendering where applicable. They are not API medians. Full navigation steps create a new page load. The browser used Vite on 4175 and FastAPI on 8417.

| Step | ms |
| --- | ---: |
| Open login form | 397 |
| Unlock through dashboard completion count | 1,654 |
| Storage page | 1,126 |
| Graph through visible SVG | 1,055 |
| Search, including debounce | 271 |
| Notes listing | 1,061 |
| Open selected note | 231 |
| Insert equation through successful PATCH | 1,237 |
| Reload through visible KaTeX | 1,067 |
| PDF viewer through canvas | 1,442 |
| Download through completion | 415 |
| Database page | 1,085 |
| Learning outline with 2,501 topics | 264 |
| Additional time until learning page heading | 3,582 |

The learning measurement below times three service reads with JSON serialization per case. It excludes HTTP, authentication and browser time. The Phase 2.6 HTTP timings are not directly comparable. The test compares all aggregate fields, module ownership, order and completeness across 100-topic pages, including the final short page.

| Topics | Full median ms | Full bytes | Outline median ms | Outline bytes |
| ---: | ---: | ---: | ---: | ---: |
| 2,501 | 309.4 | 1,084,173 | 6.6 | 536 |
| 5,001 | 571.3 | 2,167,924 | 5.9 | 537 |

The API invariant suite checks at most five statements for the database record page and eight for the difficult revision queue. The full regression recorded six test database connections during concurrent file probes, 66 readiness probes and a maximum probe duration of 124.8 ms in the first run. Its 8 MiB file medians were 134.23 ms for upload, 6.07 ms for metadata, 13.11 ms to first byte, 29.94 ms for full verified download and 14.32 ms for a 4 KiB range.

Two large archive runs exported 50,344,505 bytes each with 50,332,521 unique binary bytes across duplicated references. Export took 641 and 504 ms, validation 89 and 76 ms, publication 554 and 544 ms, preview 546 and 626 ms, and execution 1,904 and 6,493 ms. Each test directory held 201,348,013 bytes at inspection. A separate 48 MiB run sampled Chromium JS heap at 454,600,007 bytes before archive construction and 556,836,848 bytes at its highest observation. Python tracemalloc measured 2,198,088 bytes peak during archive validation. Validation took 92 ms, publication 550 ms and an independent comparison 120 ms. The browser sample excludes native memory, may miss synchronous peaks and includes fixture preparation in its baseline. The source export still assembles its archive in browser memory. The 128 MiB logical limit, 240 MiB archive cap, 230 MiB expanded cap and per-document limits are enforced independently. No larger workload guarantee is implied.

## Verification commands

Run the commands from the repository root, with an initialized isolated cluster and private test configuration. The legacy and server test workflows require exclusive access. Keep raw outputs private.

```powershell
npm run typecheck
npm run build
npm test -- --maxWorkers=1
python scripts/generate_storage_types.py --check
python scripts/generate_workspace_fields.py --check
npm audit --json
uvx pip-audit --path backend/.venv/Lib/site-packages --progress-spinner off -f json
uvx bandit -q -r backend/app -f json
python scripts/test_security_gate.py
git diff --check
git ls-files -ci --exclude-standard
git check-ignore -v .local/siriusos.env
powershell -ExecutionPolicy Bypass -File C:\SiriusOS\scripts\verify_repo_security.ps1
Set-Location backend
$py = '.\.venv\Scripts\python.exe'
$env:SIRIUSOS_USE_TEST_DB='1'
$env:RUN_STORAGE_BROWSER='1'
$env:RUN_STORAGE_RESOURCES='1'
$env:RUN_STORAGE_BENCH='1'
$env:RUN_WORKSPACE_E2E='1'
$env:RUN_MIGRATION_LARGE='1'
& $py -m pytest -q -s --tb=short
Remove-Item Env:RUN_MIGRATION_LARGE
& $py -m pytest -q tests/migration_live_recovery.py --tb=short
& $py tests/migration_rehearsal.py
& $py -m alembic -x target=test current
& $py -m alembic -x target=test check
$env:SIRIUSOS_WORKSPACE_MODE='server-test'
& $py -m pytest tests/test_storage_restart.py::test_workspace_e2e -q -s --tb=short
```

## Interpretation

The first full backend run passed 122 tests with one warning, including 14 legacy Chromium cases. The first standalone reviewed publication rehearsal passed in 141.69 seconds. It restored the pre-import backup, rejected an altered archive, imported data, checked authorization, opened the server UI in Chromium, approved a distinct activation, wrote a new task and restored a post-activation backup. A later change moved the second export to a reopened frozen profile after authenticated readback. These earlier results alone do not verify the later change.

The measured five-workflow server run passed in about 1.1 minutes, including the expected version rejection and recovery from an unavailable snapshot without IndexedDB creation. Intermediate failures included a duplicate URL message masked by generic conflict handling, note navigation timing, an intermittent extra untitled note, a PDF timeout, a missing synthetic entity registry row and Windows module discovery during ACL checks. The corrected runs retained the assertions on stored counts, rendered pages and data consistency. One concurrent frontend run failed the setup case. A one-worker run passed all 53 tests without changing the assertions or timeout.

npm audit reported zero vulnerabilities. pip-audit reported no known vulnerabilities among inspected packages and skipped two. Bandit exited 1 with 18 findings. The two new findings identify the subprocess import and fixed PowerShell invocation for Windows ACL verification. It passes a path via environment, uses no shell expansion and suppresses command output. Prior findings concern subprocess wrappers, SQL built from a fixed table inventory and bind-address checks. These findings remain visible. Scanner regression scenarios passed. Git and Docker exclusions include ZIPs, PDFs, synthetic profiles, browser output and migration evidence. No source data belongs in the repository.

## Consolidated verification

The final full run passed 124 tests with one warning in 1,311.42 seconds. This includes 14 legacy browser tests. The separate live recovery suite passed seven tests. All three throwaway upgrade and recovery stages passed. Alembic reported 0006 at head with no pending model changes. The final frontend run passed 15 files and 53 tests, TypeScript and the production build. Both contract generators passed check mode.

The strengthened authority rehearsal used a persistent disposable Chromium profile. It verified the version 1 writer was rejected, read the frozen profile again after authenticated readback, reconciled files and data, and required a separate activation approval. The editor rendered inline and block equations including derivatives, a fraction, matrix, Greek letters, an apostrophe, summation and integral. Chromium compared rendered equation sources after an edit and reload, checked the historical revision and verified the post-cutover task. The post-cutover encrypted set restored on another disposable cluster.

The isolated Windows test action also passed in 81.95 seconds with network failure and recovery assertions. It discarded a PATCH response after commit, revoked the underlying session, checked recovery of a subsequent unsent draft only after signing in again, and confirmed no replay. The test targets an existing text paragraph, separately from the equation insertion check. The original attempt to type beside a standalone equation did not reliably place the cursor.

Gitleaks 8.30.1 returned zero leaks across 22 reachable commits, seven refs and HEAD, Git index blobs, working files, untracked candidates and production assets. The gate also checked 34 sensitive exclusions and 15 legitimate asset classes. No ignored files were tracked. No files were staged, committed, removed or pushed.

## Final targeted checks and handoff

After the full run, the database response gained two additive arrays, missingKeys and emptyTextKeys. The server now stores explicit nulls as rows with no populated typed slot and preserves empty text. Existing clients still receive their dense null projection. The provider reconstructs the sparse values object. No new migration or table is needed. Historical exports can retain these distinctions. Values already collapsed by older server writes cannot be inferred retroactively.

The affected API, migration, performance and compatibility selection passed 23 tests with one warning and one skipped live browser test. The live test passed separately with RUN_STORAGE_BROWSER enabled. The reviewed publication and recovery test passed again. An additional historical null fixture exposed a SQLAlchemy row access error. After correction, both the historical fixture and independent reconciliation tests passed. The full 124-test count is from before this last compatibility correction. The affected suites were rerun separately.

The final server Chromium run passed all five workflows in about one minute. The wrapper passed in 68.82 seconds. It observed HTTP 401 on the revoked session, HTTP 412 on stale state and zero IndexedDB databases in the server context. It also checked atomic inbox conversion, a milestone, a task dependency, a practice question, a revision attempt and the distinctions between omitted, null and blank text. The final large outline appeared in 408 ms and the remaining learning rendering took 3,352 ms. The earlier table is a separate sample. The active profile still hydrates pages for the full editor. The measurements do not establish a long-term memory bound for unbounded workspace growth.

The working tree has 71 modified tracked files with 815 insertions and 120 deletions, plus 17 new files outside the index. The new files comprise the administrative command, migration test, three integration documents, preparation page and module, two scripts, five service modules including generated contracts, and three browser verification files. Existing changes cover the frontend service consumers, server guard, learning endpoints, database cell projection, reconciliation, retention, contracts, tests, exclusions and operating guidance. The branch remains phase2-backend at the baseline. There are no staged changes or new dependencies.

The next owner decision is authorization for a read-only readiness inventory. Confirm the original profile and exact browser origin, private storage and independent backup destinations, recoverable encryption material, available space and current schema. This decision does not authorize freezing a source, upgrading the development schema, importing data, switching authority, scheduling or pruning.
