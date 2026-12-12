# Phase 2.4 verification evidence

Windows 11 Home, Ryzen 5 5600H, 12 logical processors, approximately 13.9 GiB visible RAM. PostgreSQL 18.4 on loopback port 5436. Synthetic documents only. See [commands](FILE_STORAGE_OPERATIONS.md) and the [handover](PHASE_2_4_REVIEW.md).

## Persistence and rendering

The isolated Chromium harness loaded a 311,103-byte synthetic PDF over authenticated HTTP. It checked nonblank canvas output at pages 1 and 2 and a larger scale, saved progress, compared the downloaded SHA-256 and length, signed out and required 401 for another range. Each run used the same attachment and physical binding. The second run followed termination and recreation of Uvicorn. The third followed a real restart of the same test PostgreSQL cluster with the application running.

| Stage | First canvas in ms | Observed 206 responses |
|---|---:|---:|
| Initial | 363 | 5 |
| After application restart | 321 | 5 |
| After database restart | 256 | 5 |

## HTTP measurements

One HTTPX client with persistent connections. Six different text payloads per size. Exclude the first as warm-up. Each cell shows median / maximum milliseconds across five samples. The nearest-rank p95 equals the maximum with this sample size. TTFB measures first body chunk. Hashing is a separate client measurement. The duplicate column includes transfer and logical attachment creation.

| Size | Hash | Upload | Metadata | TTFB | Download | 4 KiB range | Duplicate |
|---|---:|---:|---:|---:|---:|---:|---:|
| 64 KiB | 0.05 / 0.05 | 40.91 / 49.31 | 6.55 / 8.70 | 9.01 / 16.08 | 9.23 / 17.62 | 9.07 / 11.26 | 37.97 / 41.05 |
| 1 MiB | 0.56 / 0.63 | 58.96 / 69.61 | 7.42 / 10.18 | 9.41 / 11.68 | 15.44 / 18.03 | 9.93 / 10.76 | 51.49 / 58.83 |
| 8 MiB | 4.40 / 4.55 | 168.49 / 180.56 | 8.65 / 9.61 | 16.29 / 17.79 | 67.41 / 73.72 | 10.28 / 12.39 | 164.47 / 184.01 |

All 90 transfer and metadata requests completed with byte and identity checks. At 8 MiB median throughput was 47.5 MiB/s up and 118.7 MiB/s down. Verification took 2.267 s and reconciliation dry run 1.903 s including Python startup for 57,016,320 physical bytes. A separate run with RUN_STORAGE_RESOURCES=1 synchronized two 8 MiB uploads. Both returned 201 in 429.6 and 294.7 ms. Sampled Uvicorn working set rose from 118,239,232 to 121,663,488 bytes. Observed staging reached 10,943,888 bytes. Sampling at nominal 10 ms for memory and 5 ms for staging can miss peaks. This single pair provides no statistically useful p95. These tests do not establish a process memory ceiling, WAN latency or sudden power loss behavior. The follow-up command selected 17 passing tests and deselected the already verified workspace suite.

From backend with the isolated test environment and RUN_STORAGE_BROWSER=1, RUN_STORAGE_RESOURCES=1, run the following.

```powershell
& $py -m pytest tests/test_storage_restart.py tests/test_storage_comprehensive.py tests/test_api_knowledge_and_library.py -k 'not workspace_e2e' -q -s --tb=short
```

## Audit

- `npm audit` found zero known vulnerabilities after PDF.js 6.5.438 and KaTeX 0.18.2. `npm run typecheck`, `npm run build` and 50 Vitest tests across 14 files passed.
- `uvx pip-audit --path backend/.venv/Lib/site-packages --progress-spinner off` (2.10.1) found no known third-party vulnerabilities. Two local distributions were unavailable on PyPI. Their installed metadata is older than the source.
- `uvx bandit -r backend/app -q` (1.9.4) initially flagged four swallowed storage exceptions. They now emit fixed, non-sensitive event names. The remaining two B104 findings are production checks rejecting wildcard hosts and origins in config.py, lines 337 and 341.
- Gitleaks 8.30.1 originally skipped a whole test path. The generic-api-key rule now scopes both synthetic exceptions. The gate injects temporary synthetic canaries in a separate directory and requires detection. Skip mode returned 2. Local history covers 12 reachable commits. This cannot establish coverage of unadvertised remote refs or ignored private storage.

[Final closure evidence and residual limits](PHASE_2_4_FINAL_CLOSURE.md)
