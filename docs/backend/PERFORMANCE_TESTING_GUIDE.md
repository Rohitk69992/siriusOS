# Performance testing and resource budgets

## Isolated prerequisites

Use an exclusive disposable test cluster. The pytest fixtures truncate its workspace and create a synthetic owner. They must never point to an owner database. The profile verifies the database, DML role and port. The existing migrator fixture handles fixture cleanup and ANALYZE. Start from the repository root with the existing virtual environment, Node packages, local PostgreSQL tools and Chromium available. Keep TEMP and TMP outside the checkout. Leave ports 4175 and 8417 free for the full browser suite.

```powershell
powershell -ExecutionPolicy Bypass -File infrastructure/manage_local_pg.ps1 -Action start -Mode test
$env:SIRIUSOS_USE_TEST_DB = '1'
Set-Location backend
$py = '.\.venv\Scripts\python.exe'
& $py -m alembic -x target=test current
& $py -m alembic -x target=test check
& $py -m pytest tests/test_performance_invariants.py -q
& $py -m pytest tests/performance_delivery.py -q -s --tb=short
$env:PERF_SIZE = '250'
$env:PERF_REPEAT = '3'
& $py -m pytest tests/performance_profile.py -q -s --tb=short
$env:PERF_SIZE = '2500'
$env:PERF_REPEAT = '30'
$env:PERF_WORKERS = '4'
$env:PERF_SWEEP = '1'
& $py -m pytest tests/performance_profile.py -q -s --tb=short
Remove-Item Env:PERF_SWEEP
$env:PERF_SIZE = '5000'
$env:PERF_REPEAT = '5'
$env:PERF_WORKERS = '5'
& $py -m pytest tests/performance_profile.py -q -s --tb=short
```

The optional file is outside default pytest discovery. Each invocation prints route medians, maxima, query counts, driver time and a generated JSON basename under the operating system temporary directory. Keep those files private. The structural tests run normally and check bounded SQL work, aggregate totals, first/last pages, boolean filtering, graph truncation and depth through three hops. Timing gates in the existing suite remain unchanged.

For a paired comparison use identical sizes, software, test configuration and idle-host conditions. Keep the profile file constant when testing a historical application revision in an authorized isolated checkout. Record the application revision and dirty state. In this review both runs referenced the same HEAD because edits were unstaged. The baseline used the original application with the newly created harness. The final harness also samples process counters outside timed requests and optionally runs additional loads after the paired workload.

```powershell
$before = Get-Content -LiteralPath (Join-Path $env:TEMP $baselineName) -Raw | ConvertFrom-Json
$after = Get-Content -LiteralPath (Join-Path $env:TEMP $candidateName) -Raw | ConvertFrom-Json
if ($before.size -ne $after.size -or $before.repeat -ne $after.repeat -or $before.workers -ne $after.workers) { throw 'Profile mismatch' }
foreach ($route in $before.routes.PSObject.Properties.Name) {
    $old = $before.routes.$route.median
    $new = $after.routes.$route.median
    [pscustomobject]@{Route=$route; BeforeMs=$old; AfterMs=$new; DeltaPct=[math]::Round(100*($new/$old-1),1)}
}
```

## Measurement boundaries

PERF_SIZE is a multiple of ten from 50 to 5,000. N generates N notes, N tasks, N topics, 2N resources, 2N checkbox records, 4N note revisions, 6N relationship edges, 10N activities, N/10 projects and collections each and N/5 tags. A smaller linked cross-domain fixture supplies the remaining records. The profile uses deterministic UUID ranges and modular distributions for rare search terms, hot tags, timestamps, status, archive and trash. Auxiliary IDs and authentication material are ephemeral. The collection tree has five-way branching. The learning fixture deliberately concentrates all topics in one track. Some endpoints contain only the small fixture. Results cannot predict every owner distribution.

The ASGI transport includes application serialization, HTTPX handling and database round trips. It buffers responses in the client. It excludes browser rendering, network transit and TLS. Warm-up is one untimed-for-summary request per endpoint. The first request is neither cold process startup nor a cold OS cache. Percentiles use nearest rank with at least 30 samples for p95 and 100 for p99. The profile limits repeats to 100 and mixed workers to eight. The optional sweep separately runs fixed widths 1, 5, 10 and 20. Every assertion failure stops the affected test. Investigate non-success responses before interpreting throughput.

The runner checks for at least 1 GiB free in temporary storage, a 900-second elapsed budget at workload boundaries and 1,500 MiB Windows working set before each route. These are cooperative guards. Allow additional headroom on the PostgreSQL volume. The tests do not reclaim personal files, flush caches or change server memory settings. The database fixtures clean their own tables. Review only generated synthetic temporary outputs through normal private retention procedures.

## Verification commands

From the repository root, run the browser build first. Run the following backend commands sequentially. The full suite restarts PostgreSQL on port 5436 and exercises private file storage.

```powershell
npm run typecheck
npm run build
npm test
python scripts/generate_storage_types.py --check
npm audit --json
uvx pip-audit --path backend/.venv/Lib/site-packages --progress-spinner off -f json
uvx bandit -q -r backend/app -f json
python scripts/test_security_gate.py
Set-Location backend
$env:SIRIUSOS_USE_TEST_DB = '1'
$env:RUN_STORAGE_BROWSER = '1'
$py = '.\.venv\Scripts\python.exe'
& $py tests/migration_rehearsal.py
& $py -m pytest tests/migration_live_recovery.py -q --tb=short
$env:RUN_STORAGE_BENCH = '1'
$env:RUN_STORAGE_RESOURCES = '1'
$env:RUN_WORKSPACE_E2E = '1'
$env:RUN_MIGRATION_LARGE = '1'
& $py -m pytest -q -s --tb=short
Set-Location ..
git diff --check
powershell -ExecutionPolicy Bypass -File C:\SiriusOS\scripts\verify_repo_security.ps1
```

Keep output private. The reported full run used a unique temporary pytest base outside Git. Do not reuse an existing directory as a pytest base because pytest can clear it. See [storage operations](FILE_STORAGE_OPERATIONS.md) and [migration operations](MIGRATION_OPERATIONS.md) for isolation and recovery details.
