# Phase 2.6 benchmark measurements

Warm authenticated ASGI requests with real loopback PostgreSQL. Times are milliseconds. Delta and percentage compare medians. The first request and subsequent 30 samples are separate. Each p95 is the 29th ordered warm observation. The last column is the median of a separate five-sample capacity run at twice the generated volume. SQL time is the sum of driver cursor calls per request, excluding Python result processing. Statement counts include authentication.

| Route | Before | After | Delta | Change | p95 before | p95 after | First after | Max after | SQL calls before / after | SQL ms after | Bytes after | Double volume |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| session | 3.79 | 4.2 | +0.41 | +10.8% | 4.66 | 4.78 | 6.07 | 5.03 | 1 / 1 | 0.37 | 338 | 4.54 |
| dashboard | 80.83 | 28.59 | -52.24 | -64.6% | 231.46 | 36.74 | 265.6 | 38.13 | 17 / 21 | 11.12 | 8658 | 41.33 |
| resources | 10.75 | 13.41 | +2.66 | +24.7% | 13.66 | 15.14 | 22.44 | 15.4 | 5 / 5 | 3.45 | 42270 | 21.12 |
| tagged | 13.27 | 16.22 | +2.95 | +22.2% | 14.16 | 22.51 | 16.83 | 24.17 | 5 / 5 | 6.99 | 42252 | 23.57 |
| collections | 6.3 | 10.1 | +3.80 | +60.3% | 6.96 | 11.97 | 17.17 | 12.45 | 3 / 3 | 1.4 | 16217 | 10.23 |
| notes | 8.35 | 14.05 | +5.70 | +68.3% | 9.6 | 16.41 | 23.38 | 17.31 | 4 / 4 | 3.77 | 19067 | 13.22 |
| note | 7.15 | 9.48 | +2.33 | +32.6% | 9.29 | 11.78 | 19.62 | 11.78 | 6 / 6 | 1.89 | 1542 | 12.8 |
| search | 20.26 | 23.21 | +2.95 | +14.6% | 22.88 | 29.22 | 149.2 | 29.44 | 14 / 14 | 9.98 | 11822 | 33.61 |
| rare | 21.32 | 29.65 | +8.33 | +39.1% | 25.91 | 36.09 | 40.75 | 36.78 | 14 / 14 | 14.01 | 11305 | 38.5 |
| graph | 730.51 | 53.18 | -677.33 | -92.7% | 1049.2 | 57.19 | 63.08 | 57.23 | 11 / 12 | 5.76 | 21988 | 113.32 |
| focus | 754.88 | 13.38 | -741.50 | -98.2% | 925.28 | 15.72 | 16.66 | 16.13 | 11 / 14 | 4.4 | 2517 | 20.8 |
| backlinks | 666.48 | 14.13 | -652.35 | -97.9% | 782.97 | 16.54 | 21.85 | 17.49 | 15 / 17 | 4.64 | 1038 | 20.53 |
| tasks | 11.01 | 12.56 | +1.55 | +14.1% | 12.66 | 14.94 | 23.58 | 17.05 | 7 / 7 | 3.62 | 29302 | 22.1 |
| projects | 11.45 | 12.74 | +1.29 | +11.3% | 12.95 | 15.48 | 23.4 | 19.58 | 8 / 8 | 3.04 | 27974 | 16.7 |
| learning | 234.76 | 222.37 | -12.39 | -5.3% | 287.98 | 264.8 | 134.61 | 267.32 | 11 / 11 | 51.39 | 1155098 | 352.62 |
| revisions | 239.96 | 15.3 | -224.66 | -93.6% | 326.15 | 18.42 | 23.61 | 18.57 | 7 / 8 | 5.16 | 33595 | 17.19 |
| records | 290.55 | 11.0 | -279.55 | -96.2% | 415.3 | 14.54 | 22.03 | 16.9 | 5 / 6 | 2.68 | 9205 | 13.26 |
| filtered | 276.22 | 59.36 | -216.86 | -78.5% | 382.9 | 197.72 | 65.3 | 198.92 | 5 / 7 | 6.03 | 9205 | 104.71 |
| calendar | 5.78 | 6.79 | +1.01 | +17.5% | 6.34 | 10.31 | 14.18 | 10.61 | 3 / 3 | 0.94 | 425 | 7.64 |
| activity | 7.68 | 8.72 | +1.04 | +13.5% | 9.05 | 11.89 | 12.54 | 12.26 | 3 / 3 | 2.22 | 11405 | 10.84 |
| analytics | 265.4 | 26.03 | -239.37 | -90.2% | 380.77 | 31.95 | 36.79 | 154.98 | 14 / 13 | 10.48 | 48105 | 45.05 |
| files | 6.57 | 7.89 | +1.32 | +20.1% | 8.01 | 9.55 | 11.59 | 9.73 | 5 / 5 | 1.3 | 702 | 10.03 |
| download | 47.21 | 31.11 | -16.10 | -34.1% | 57.04 | 40.9 | 32.87 | 41.06 | 6 / 5 | 1.44 | 8388608 | 32.84 |
| partial | 13.86 | 15.31 | +1.45 | +10.5% | 15.04 | 20.71 | 18.44 | 25.34 | 5 / 5 | 1.33 | 4096 | 16.5 |

## Concurrent sweep

40 authenticated requests per width, with eight task creations plus search, focused graph, records, dashboard, byte ranges and session reads. Each batch waits for its slowest request. All 160 returned successfully. No checked-out connections remained after each width.

| Width | Median ms | p95 ms | Max ms | Requests/s | Process CPU s | Peak checked out | End RSS MiB |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 19.43 | 41.56 | 59.11 | 44.32 | 0.656 | 1 | 153.4 |
| 5 | 50.95 | 71.63 | 78.86 | 77.22 | 0.547 | 5 | 153.9 |
| 10 | 118.07 | 200.41 | 222.44 | 50.7 | 0.828 | 10 | 154.4 |
| 20 | 249.56 | 321.56 | 346.36 | 57.27 | 0.969 | 10 | 155.4 |

## Interpretation

The before and after profiles ran on December 13, 2026 on Windows with an AMD Ryzen 5 5600H. The OS reported 13.86 GiB usable and approximately 3.87 GiB free before testing. PostgreSQL 18.4 reported 100 maximum connections, 16,384 shared buffer pages and 4,096 KiB work_mem. The API used Python 3.11.9, FastAPI 0.165.2, SQLAlchemy 2.1.10, psycopg 3.3.9, Pydantic 2.14.4 and HTTPX 0.29.0. See the [testing guide](PERFORMANCE_TESTING_GUIDE.md) for volume formulas and commands. See the [index audit](POSTGRESQL_INDEXING_STRATEGY.md) for selected plan nodes.

The medium profile generated 2,500 notes, 5,000 resources, 250 collections, 500 tags, 2,500 tasks, 250 projects, 2,500 topics, 10,000 note revisions, 5,000 records, 15,000 relations and 25,000 activities, plus the linked fixture. Test seeding uses bulk inserts. API timing begins after ANALYZE. Unlock took 197.09 ms before and 221.61 ms after as single observations. A normal authenticated session request used one statement. Argon2id, expiry, revocation checks, CSRF and persistent rate limits were unchanged.

The four-worker comparison used the same 40-request mix of task creation, reads and ranges. Throughput changed from 14.34 to 78.41 requests/s. Median latency moved from 52.12 to 32.64 ms and p95 from 403.68 to 88.33 ms. This run had zero HTTP errors. The separate width sweep includes more expensive reads, so compare its rows only with each other.

The pool retained five steady connections, up to five overflow and a 30-second checkout timeout. The 20-wide batch used all ten available connections. Throughput peaked at width five in this sweep. The process returned to zero checked-out connections after each width. Its high-water working set was 344.88 MiB including the client, seeding and query plan instrumentation. Database statistics showed zero deadlocks and zero temporary bytes at inspection. These cumulative counters do not rule out short lock waits. A higher pool limit would add database pressure without measured benefit. No cache, server setting, worker count or authorization shortcut changed.

The largest latency improvements coincide with reduced materialization. For some routes the query count increased because an inexpensive count or ID selection now precedes page hydration. Smaller reads and searches were slower in this paired run. Rare search rose 8.33 ms in the median. Both search p95s remained below 37 ms. These are single pairs on a shared desktop. They cannot distinguish runtime variance from small implementation effects. Timings include the first byte through complete body reception. Serialization and pool waiting were not separately isolated. Output sizes matched on 23 routes. Dashboard varied from 8,661 to 8,658 bytes across reseeded runs. The structural tests verify totals and list bounds independently of payload length.

Simple reads met the 100 ms p95 goal, ordinary paged reads met 150 ms, search met 250 ms and dashboard, graph and typed filtering met 300 ms. The learning track list exceeded the ordinary page budget at 264.8 ms. Its single nested track included 2,501 topics and the response was 1,155,098 bytes. The double-volume median reached 352.62 ms. A separate summary projection or explicit child paging would require a client contract decision. No fields were removed to meet the target. The five-sample larger run is a capacity probe only. No p99 is inferred.


## Phase 2.8 architectural closure measurements

Measured on December 14, 2026 on Windows 11 against the isolated `siriusos_test` PostgreSQL 18 cluster (`127.0.0.1:5436`), loopback Uvicorn (`8417`), and Vite (`4175`) with Chromium (`Playwright`).

### Route-scoped overview vs full hydration (`RUN_WORKSPACE_SCALE=1`)

Fixture: `1,003` notes, `1,002` resources, `2,502` learning topics, `1` custom database (`tests/e2e/workspace-server.spec.ts`).

| Probe | API requests | Decoded response bytes | Wall time ms | Sampled JS heap bytes | Loaded notes / DBs / topics |
| --- | ---: | ---: | ---: | ---: | --- |
| `serverSnapshot` (`full`) | 1,074 | 5,844,905 | 8,525 | 20,249,364 | 1,003 / 1 / 2,502 |
| `serverSnapshot` (`overview` `/`) | 1 | 30,993 | 60 | 16,688,368 | 12 / 0 / 0 |
| Dashboard route reads | 8 | 64,665 | 1,144 | — | `0` topic pages |
| Learning route reads | 6 | 31,564 | — | — | `1` topic page (`25` items) |

Navigation across three cycles between Notes page 2 (`Scale note 999`) and Knowledge Vault page 2 without full page reload:
- Cycle 0: Notes `1,252 ms`, Vault `1,134 ms`, retained heap `24,207,368` B.
- Cycle 1: Notes `661 ms`, Vault `553 ms`, retained heap `23,214,960` B.
- Cycle 2: Notes `596 ms`, Vault `509 ms`, retained heap `23,556,936` B (baseline `15,485,060` B -> end `23,556,836` B).

### Learning service outline vs full hydration (`test_large_learning_outline_and_pages`)

| Topics | Full median ms | Full JSON bytes | Outline median ms | Outline JSON bytes |
| ---: | ---: | ---: | ---: | ---: |
| 100 | 12.8 | 44,238 | 5.0 | 533 |
| 2,501 | 395.9 | 1,084,173 | 5.3 | 536 |
| 5,001 | 414.8 | 2,167,924 | 6.5 | 537 |

### 256 MiB migration archive & replacement recovery

- Standalone Chromium export (`RUN_MIGRATION_256=1 node tests/migration-source.mjs`, `8` distinct synthetic PDFs): `268,442,448` unique/logical bytes, `268,455,898`-byte `ZIP_STORED` archive, `1,491 ms` export duration, `169,259,929 B` initial -> `270,074,361 B` peak sampled JS heap (native Blob/browser memory excluded).
- Earlier 48 MiB (`50,332,521` unique bytes) trade-off comparison: baseline `575 ms` (`556.8 MB` sampled heap peak) vs `Blob`-handle revision `886 ms` (`555.2 MB` sampled heap peak).
- Consolidated `test_reviewed_publication` (`RUN_AUTHORITY_256=1`): `hash 0.193s`, `validate 0.345s`, `validation_heap 2,165,830 B` (`tracemalloc` peak), `publication 7.332s`, `review 4.632s`, `reassign 2.801s`.

### Storage concurrent probes and single-stream medians (`test_storage_restart`)

- Concurrent `48 MiB` (`50,332,178` B) PDF uploads: Uvicorn RSS `122,355,712` -> `176,283,648` bytes, staging peak `100,664,356` bytes, uploads `1,144.7 ms` & `1,035.4 ms`, `65` health probes (`max 155.5 ms`), `6` steady/max app DB connections, `109.7%` CPU across cores.
- `8 MiB` (`8,388,608` B) file medians (`5` warm samples): hash `4.29 ms`, upload `142.42 ms`, metadata `6.58 ms`, TTFB `13.77 ms`, full verified download `32.63 ms`, `4 KiB` range `15.22 ms`, duplicate upload `128.80 ms`.
