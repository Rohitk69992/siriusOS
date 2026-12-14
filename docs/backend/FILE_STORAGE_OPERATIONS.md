# Isolated storage operations

## Phase 2.8 integration

For the isolated integrated app use [the coordinated test profile](LOCAL_FULL_STACK_OPERATIONS.md). Its ports and vault differ from the direct API development commands below. Keep the profiles separate.

Use PowerShell with the private configuration described in [local database setup](LOCAL_DATABASE_SETUP.md). These commands target the disposable test cluster. Tests clear its tables. Never use a personal storage directory. Choose an empty private directory or an existing matching test root. Review Windows ACLs and any staging and quarantine overrides first.

```powershell
Set-Location C:\SiriusOS
powershell -ExecutionPolicy Bypass -File infrastructure\manage_local_pg.ps1 -Action start -Mode test
$env:SIRIUSOS_USE_TEST_DB = '1'
$env:SIRIUSOS_ENVIRONMENT = 'test'
$env:SIRIUSOS_STORAGE_ROOT = Join-Path $env:LOCALAPPDATA 'SiriusOS\isolated-test-vault'
Set-Location backend
$py = '.\.venv\Scripts\python.exe'
& $py -m alembic -x target=test current
& $py -m alembic -x target=test upgrade head
& $py -m alembic -x target=test check
& $py -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second shell from the repository root run `npm run dev -- --host 127.0.0.1`. Inspect [Swagger](http://127.0.0.1:8000/docs) and [health](http://127.0.0.1:8000/api/v1/health). Stop foreground services with Ctrl+C before exclusive tests. After startup initialized the root, inspect it from the configured backend shell.

```powershell
& $py -m app.cli.storage config --target test
& $py -m app.cli.storage readiness --target test
& $py -m app.cli.storage usage --target test
& $py -m app.cli.storage verify --target test
& $py -m app.cli.storage reconcile --target test
```

Investigate nonzero results. Keep output private. Reconciliation defaults to dry run. Targeted actions include `clean-staging`, `clean-quarantine`, `retry-publications` and `retry-deletions`. Review references, retention, backups and target before explicitly adding `--apply`. Initialization can create directories and marker files.

## Synthetic upload and browser verification

Build first. The harness uses temporary storage, a generated owner, Node with TypeScript stripping and installed Chromium. Leave 4175 and 8417 free. The restart test interrupts PostgreSQL on 5436. For logout only, enable `RUN_WORKSPACE_E2E` and `OFFLINE_ONLY` and run `& $py -m pytest tests/test_storage_restart.py -k workspace -q`. Clear the filter before a full run.

```powershell
Set-Location C:\SiriusOS
npm run typecheck
npm run build
npm test -- --maxWorkers=2
Set-Location backend
& $py -m pytest tests/test_storage_comprehensive.py tests/test_api_knowledge_and_library.py -q
$env:RUN_STORAGE_BROWSER = '1'
$env:RUN_STORAGE_BENCH = '1'
$env:RUN_WORKSPACE_E2E = '1'
& $py -m pytest -q --tb=no
Set-Location ..
powershell -ExecutionPolicy Bypass -File C:\SiriusOS\scripts\verify_repo_security.ps1
```

Only stop a cluster you started and control. Use `powershell -ExecutionPolicy Bypass -File infrastructure\manage_local_pg.ps1 -Action stop -Mode test`.


## Development migration decision

Development reported 0004. From the backend directory use a fresh PowerShell session with the private development configuration. Confirm the revision with `& .\.venv\Scripts\python.exe -m alembic -x target=dev current`. Review the record version changes in 0005 and storage changes in 0006. Preserve a recoverable copy first. Only after owner approval use `& .\.venv\Scripts\python.exe -m alembic -x target=dev upgrade 0006` and repeat current. The upgrade command is for the owner and was deliberately not run on development.

Include `RUN_STORAGE_RESOURCES=1` alongside the three existing feature flags to enable the concurrent Windows process and staging measurements. From the repository root, run `python scripts/generate_storage_types.py --check` to check the generated storage DTOs against the exported API schema.

For consistent PostgreSQL + File Vault backups, encryption, destination validation, and isolated object restoration, follow [`BACKUP_OPERATIONS_AND_DR_RUNBOOK.md`](BACKUP_OPERATIONS_AND_DR_RUNBOOK.md). During active backup capture, permanent deletion holds (`siriusos:backup:deletion_hold`) defer physical object unlinking cleanly until the backup worker releases its lock.
