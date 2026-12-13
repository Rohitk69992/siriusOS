# SiriusOS Phase 2.6 engineering review

## Decision and scope

The work stays on phase2-backend from fdeb3d0806833448000b506ce095ed9b9581bb48. The initial checkout was clean. Measurements use a synthetic owner and PostgreSQL on the isolated test port 5436 or disposable PostgreSQL instances. The normal frontend continues to use IndexedDB. Development on port 5435 was outside the test plan and its current revision was not inspected. The isolated schema is 0006. No owner migration, credential change, development upgrade, deployment, dependency installation into the project, Git staging, commit or push was performed.

The [benchmark tables](PERFORMANCE_BENCHMARK_REPORT.md) compare all 24 routes, including regressions. The [index audit](POSTGRESQL_INDEXING_STRATEGY.md) records every index, scan observations and candidate foreign keys. The [testing guide](PERFORMANCE_TESTING_GUIDE.md) describes isolated reproduction and safety budgets.

## Query and API decisions

- Graph browsing previously loaded all active nodes and all edges before truncation. The ordinary browse path now streams titles and IDs, keeps a bounded heap with Python Unicode ordering, hydrates only the selected IDs and fetches edges inside that set. It still scans titles for an exact count. A focused request follows incident links up to three hops and then applies active-node checks, type filtering and traversal. This prevents a deleted intermediate node from connecting otherwise unreachable nodes. Backlinks start with incoming candidates. Global graph text search still needs broad context for neighbor expansion. Dense neighborhoods can still be expensive.
- Database record pages previously hydrated 5,001 rows and their cells to return 50. Default paging now applies a stable SQL order and offset before hydration. Filtered reads stream typed cells in groups of 256. They retain matching IDs and sort keys, preserving existing Python substring and lexical sorting semantics for numbers, dates, checkbox values, arrays and references. They still scale with scanned cells. SQL casts or a numeric sort would change the existing contract. No new compound filter or saved-view behavior was introduced.
- Revision counts use filtered PostgreSQL aggregates. Only the requested page receives history and related data. The total still includes all eligible topics and hasMore uses the selected filter. Topic dependencies and relation lookups use array predicates. Existing task, calendar, project, collection and activity page contracts remain in place. The profile found bounded statement counts for the measured lists. Offset costs remain for deep pages.
- Dashboard queries now count all eligible tasks and projects but select at most four priorities, six overdue and six scheduled tasks, four active projects and six upcoming revisions. Analytics computes task counts, resource groupings, time totals and topic statistics in PostgreSQL. Time windows retain the configured local date boundary. Progress, rounding, soft-deletion and archive policies remain domain-specific.
- Common and rare searches use the existing capped per-domain queries, including PostgreSQL text ranking and substring fallbacks. The rare resource plan estimated one match and found 46, with 4,955 rows filtered. The scan took about four milliseconds. A new search service, statistics extension or substring index was not justified by the measured requests.
- ASGI metrics now label requests with the registered route pattern or a constant fallback. The private profile records driver timings, bounded query plans with parameters and predicates omitted, process counters, response bytes and checked-out connections. It adds no diagnostic endpoint. Access control, transaction scope, optimistic preconditions and authentication costs stay on the normal request path.

## Storage and integrity

The service already releases the metadata transaction before streaming. It acquires a bounded read slot, checks the physical key, file identity and length, hashes all bytes and rewinds the same open descriptor. Even a 4 KiB suffix performs full verification. The measured 8 MiB range workload read 260,300,800 process I/O bytes over 31 requests including warm-up. These counters include cached reads and non-file traffic. They do not measure physical disk misses.

The changed response block is 256 KiB, previously 64 KiB. Full 8 MiB median delivery moved from 47.21 to 31.11 ms. Short ranges still read exactly the requested length after verification. The 4 KiB median moved from 13.86 to 15.31 ms. Smaller worker handoff counts help full downloads. They cannot remove the cost of complete integrity verification. With 16 slots the data portion of one outstanding response block per reader is at most 4 MiB, excluding transport buffers and hash state.

A cached success, timestamp or size would miss same-length corruption. Requested-chunk hashes alone would miss corruption elsewhere. A trusted chunk manifest would require its own lifecycle and still change that guarantee. Retain full SHA-256. The open handle reduces path replacement risk. It cannot prevent a compromised host from changing bytes after verification. Existing ETags, private no-store headers, conditional handling and single-range rules remain. Unsupported multiple ranges return 416. Shielded cleanup releases the descriptor and slot on cancellation.

## Migration scalability

The browser still uses a single IndexedDB snapshot, a 4,096-blob ceiling, 128 MiB aggregate logical binary cap, 32 MiB per structured entry and stored ZIP v2. The reader limits incoming archives to 240 MiB, expanded data to 230 MiB and entries to 4,102. It hashes in 1 MiB reads. The file service independently enforces its per-object maximum. These limits are cumulative. Passing one does not imply the others will pass. The browser retains the snapshot and blobs during ZIP generation. Structured JSON, the source projection and custom cells still occupy memory. The exercise does not establish multi-gigabyte capacity.

For ID-bearing graph inserts, the writer batches at most 256 consecutive rows of the same shape and respects parent dependency order. Returned values are verified by ID. Omitted fields retain server defaults. Joins without source IDs and specialized cell conversion retain separate checks. These are statement batches within the existing transaction, without intermediate logical commits. The independent reconciler streams actual destination rows in groups of 256 against independently built expectations. It still accounts for missing, extra and mismatched keys and retains file verification. The ledger, stale-plan checks, exclusive worker lock, unchanged-destination rollback and shared-object protection remain in place.

| Structured conversion | Statements | Write seconds | Reconciliation seconds | Peak traced bytes |
|---|---:|---:|---:|---:|
| 2,500 generated notes before | 5,011 | 10.425 | 1.219 | 10,661,484 |
| 2,500 generated notes after | 31 | 5.388 | 1.297 | 6,799,925 |
| 5,000 generated notes after | 51 | 11.275 | 2.698 | 9,546,215 |

The isolated conversion probe uses the real mapper, relational writer and independent verifier with tags, nested collections and preferences. The measurement begins after fixture construction. It excludes ZIP input, transaction commit and browser work. Statement count covers persistence only. With Python allocation tracing enabled, throughput changed from about 240 to 464 generated notes/s. Write time fell 5.037 seconds or 48.3%. Traced peak fell 36.2%. Independent readback took 78 ms longer. The larger run is separate from the PDF archive rehearsal.

## Browser migration and recovery

The final Chromium rehearsal used 21 top-level records across the 16 collections plus nested data and preferences. Two logical PDFs shared one 50,332,521-byte object in a 50,344,505-byte ZIP. The separate live recovery suite exercised the small synthetic PDF archive, sparse legacy imports and invalid inputs. Both large cases verified fresh-context restore and retained the original source.

| Scenario | Export ms | Validate ms | Repeated file preparation ms | Preview ms | Execution interval ms |
|---|---:|---:|---:|---:|---:|
| Normal response | 681 | 93 | 584 | 809 | 1,988 |
| Lost response and retry | 505 | 78 | 570 | 527 | 7,256 |

These single observations include verification of an interrupted publication. Both execution intervals include stale-plan refusal. The retry also includes CLI preview and a subprocess exiting after commit. They do not isolate first-publication time or commit latency. Each temporary test directory contained 201,348,013 logical file bytes after rollback, including interrupted parts. Hard links can share physical data. The parent pytest process peaked at 585,748,480 bytes across the entire regression. Browser peak memory, peak allocated disk space and an isolated migration process peak were not measured. The structured probe reports Python allocations separately.

## PDF delivery results

The standalone profile used generated one-page PDFs, the normal upload endpoint and authenticated ASGI reads. The first of six iterations is excluded from the medians. Four simultaneous 4 KiB ranges form a separate single batch for each size. The larger files include a synthetic stream, so these results describe delivery rather than rendering complex content.

| PDF bytes | Verification ms | Full ms | Suffix ms | Four readers ms | Batch CPU ms | Process read bytes |
|---:|---:|---:|---:|---:|---:|---:|
| 66,060 | 0.39 | 9.81 | 8.61 | 277.39 | 62.50 | 297,008 |
| 1,049,104 | 1.21 | 16.48 | 16.19 | 34.91 | 31.25 | 4,229,184 |
| 8,389,136 | 7.38 | 35.58 | 20.49 | 64.04 | 62.50 | 33,589,312 |
| 50,332,178 | 41.31 | 142.98 | 54.79 | 110.09 | 234.38 | 201,361,480 |

The first concurrent sample was unusually slow. It is a single observation and its cause was not established. The profile process peaked at 592,539,648 bytes including generated PDFs, buffered HTTPX responses and the application. A separate Uvicorn benchmark with 64 KiB, 1 MiB and 8 MiB text fixtures reported median first-byte times of 8.63, 9.56 and 14.79 ms. Full transfers took 8.77, 11.76 and 37.31 ms. The concurrent near-limit storage test recorded 69 health probes with a maximum latency of 131.2 ms. The integrity probe changed a byte outside the requested range without changing file length. The service returned 503. A simulated transport disconnect closed the real stream and made all reader slots available again.

## Operations and maintenance

The test cluster reported autovacuum enabled, analyze and vacuum scale factors of 0.1 and 0.2, and a statistics target of 100. After fixture cleanup the catalog estimated 15 dead tuples, one live tuple and 582 changes since analysis across public tables. No lock wait was visible in that sample. These values reflect repeated fixture truncation and cannot support a long-term bloat estimate. Review per-table live and dead rows, last analyze times, growth and actual plans after a large authorized import. Keep routine autovacuum. Investigate materially wrong estimates on correlated filters before adding statistics or changing thresholds. No disruptive maintenance was run. Query statistics extensions would add deployment and statement privacy considerations. The scoped harness sufficed.

The normal API remains synchronous where it uses synchronous database work. File reads run through the existing bounded thread handoff. The benchmark found no reason to change the pool, add distributed infrastructure, cache private responses or reduce password hashing. The deployment topology, OpenAPI and client data provider are unchanged. A future backup phase will need a consistent database and file snapshot. A future integration decision should account for large nested track responses and browser ZIP memory. Neither phase began.

## Verification and Git state

The [testing guide](PERFORMANCE_TESTING_GUIDE.md) provides commands. The full isolated regression passed 104 tests with one warning in 550.50 seconds. No failures or skips were reported. It included authentication, CSRF, OpenAPI and TypeScript compatibility, storage integrity, concurrent mutation, migration and new structural tests. The nested browser suite passed 14 checks. Seven supplemental live migration tests passed in 44.44 seconds, including in-flight PostgreSQL and Uvicorn interruption, mismatch rejection, replay and rollback. The separate PDF test passed in 8.58 seconds. The independent disposable upgrade, import and restore rehearsal passed from 0004 to 0006. Alembic check found no drift.

The frontend passed 53 tests in 15 files. Type checking, production build and generated storage type checks passed. npm reported zero vulnerabilities. pip-audit reported zero known vulnerabilities among auditable packages and skipped two unpublished packages. Bandit exited 1 with three reviewed medium findings. B104 in config.py lines 344 and 348 flags literal wildcard hostnames in rejection checks. B608 at migration_rehearsal.py line 47 flags fingerprint SQL that uses fixed workspace table names and metadata-derived keys. No request data supplies those identifiers. There were no suppressions. The standalone repository scanner regression completed all 18 scenarios.

The mandatory gate reported zero leaks with Gitleaks 8.30.1 across 19 reachable commits, 8 local refs and HEAD, index blobs, working files, untracked candidates and production artifacts. No ignored file was tracked. All 25 sensitive path checks and 11 permitted asset checks passed. Whitespace validation passed.

The working tree contains 14 modified files and seven additions. The nine changed runtime files cover the attachment route, main request logger and the database, graph, insights, learning, migration graph, migration reconciliation and relationship modules. Five existing documents link to the updated decisions. The new files are three test modules and four documents including this review. There were no deletions, new migrations or dependency changes. The index is unchanged.
