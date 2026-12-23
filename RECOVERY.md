# siriusOS recovery

SiriusOS links notes, reading lists, tasks and files. The Vite client includes browser storage and server integration. FastAPI handles owner authentication, session and CSRF checks, PostgreSQL persistence and protected file storage.

## Source record for 2026-12-23

[siriusOS](https://github.com/Rohitk69992/siriusOS) on `phase3-ui-redesign` at `d14bae465d477fa15559a160e44f0ed863f82db4` is the inspected source before this guide. A commit identifies source, not a last known passing build.

Branch tips at inspection

- `main` at `d598952f3ef96109c63b29d426fb3045b22dfc6d`
- `phase2-backend` at `bd882c315dd79219a8c635002f52268ec0f2c432`
- `phase3-ui-redesign` at `d14bae465d477fa15559a160e44f0ed863f82db4`
- `phase4-production-deployment` at `d1b84cada5b538cf29bcaf7db6dd3d4371dac9e5`

Observed checkout pins. To continue one of these snapshots, substitute its hash for the source below. Keep each working directory separate.

- `phase3-ui-redesign` at `b0392e074302a7fac0673f94d80eeb58e3e76d52`

A local checkout was inspected. Git cannot reconstruct private settings, ignored state or unsaved changes. Preserve the index, working files, local refs and any stashes in an encrypted snapshot before changing branch.

## Fresh Windows checkout

Install Git for Windows and PowerShell. Authenticate with an authorized account using Git Credential Manager. Install Python with the Windows launcher. Use 3.11 as a reconstruction baseline unless the project manifest specifies otherwise. Install Node.js and npm. Follow the package engine constraints and lockfile. Start in a new parent directory. Review storage and network requirements before fetching a full clone. Stop after any failed command.

```powershell
$source = "d598952f3ef96109c63b29d426fb3045b22dfc6d"
git clone --branch phase3-ui-redesign https://github.com/Rohitk69992/siriusOS.git siriusOS
if ($LASTEXITCODE) { throw "Clone failed" }
Set-Location siriusOS
git switch -c recovery-$($source.Substring(0,8)) $source
if ($LASTEXITCODE -or (git rev-parse HEAD) -ne $source) { throw "Source check failed" }
git status --short
```

## Dependencies and private inputs

GitHub language inventory includes Python, TypeScript, PowerShell, JavaScript, CSS, HTML, Mako. Inspect `backend/pyproject.toml`, `infrastructure/docker-compose.yml`, `package-lock.json`, `package.json` for versions and build requirements. Do not commit recovered settings or data. Use a separate encrypted store for irreplaceable inputs. No external backup ID or validated restore was established.

`package.json` declares `@dnd-kit/core ^6.3.1`, `@dnd-kit/sortable ^10.0.0`, `@dnd-kit/utilities ^3.2.2`, `@fontsource/inter ^5.2.6`, `@fontsource/jetbrains-mono ^5.2.6`, `@radix-ui/react-checkbox ^1.3.3`, `@radix-ui/react-dialog ^1.1.15`, `@radix-ui/react-dropdown-menu ^2.1.16`, `@radix-ui/react-popover ^1.1.15`, `@radix-ui/react-select ^2.2.6`, `@radix-ui/react-switch ^1.2.6`, `@radix-ui/react-tabs ^1.1.13`, `@radix-ui/react-tooltip ^1.2.8`, `@tanstack/react-query ^5.90.2`, `@tiptap/core ^3.35.1`, `@tiptap/extension-code-block-lowlight ^3.35.1`, `@tiptap/extension-image ^3.35.1`, `@tiptap/extension-link ^3.35.1`, `@tiptap/extension-mathematics ^3.35.1`, `@tiptap/extension-placeholder ^3.35.1`.

Selected version constraints include `SQLAlchemy>=2.0.35,<3.0`, `psycopg[binary]>=3.2.0,<4.0`, `pydantic>=2.9.0,<3.0`, `fastapi>=0.115.0,<1.0`, `uvicorn[standard]>=0.32.0,<1.0`, `pytest>=9.0.3,<10.0`.

Configuration names found in settings or examples include `SIRIUSOS_DB_APP_PASSWORD`, `SIRIUSOS_DB_APP_USER`, `SIRIUSOS_DB_ECHO`, `SIRIUSOS_DB_HOST`, `SIRIUSOS_DB_MAX_OVERFLOW`, `SIRIUSOS_DB_MIGRATION_PASSWORD`, `SIRIUSOS_DB_MIGRATION_USER`, `SIRIUSOS_DB_NAME`, `SIRIUSOS_DB_POOL_SIZE`, `SIRIUSOS_DB_POOL_TIMEOUT`, `SIRIUSOS_DB_PORT`, `SIRIUSOS_ENVIRONMENT`, `SIRIUSOS_TEST_DB_APP_PASSWORD`, `SIRIUSOS_TEST_DB_APP_USER`, `SIRIUSOS_TEST_DB_HOST`, `SIRIUSOS_TEST_DB_MIGRATION_PASSWORD`, `SIRIUSOS_TEST_DB_MIGRATION_USER`, `SIRIUSOS_TEST_DB_NAME`, `SIRIUSOS_TEST_DB_PORT`. Check defaults and required fields for your selected services.

The local phase3-ui-redesign checkout predates its remote tip. Follow the source pins below for exact recovery. Review the phase4-production-deployment branch separately. The audited main README describes integration under review. Do not activate a personal migration based on a successful test.

## Preserve the workspace first

Keep the original browser profile and IndexedDB origin intact. Preserve a consistent encrypted application recovery set, catalogue, database dump, object store, migration evidence, owner settings and independent recovery key. Store the key separately. Recover .local/siriusos.env privately and inspect backend/app/core/config.py for the SIRIUSOS_ settings, role separation and path precedence. Use PostgreSQL 18 with the project-specific clusters. Development uses port 5435 and database siriusos. Only the isolated test cluster on 5436 may run backend tests. Keep the application role separate from the Alembic migrator.

Read [the disaster recovery runbook](docs/backend/BACKUP_OPERATIONS_AND_DR_RUNBOOK.md) before provisioning roles, a fresh cluster, backup destination or keys. Confirm the original authority and revision before a schema change. On a separately authorized source backup, from backend with its environment active, run

```powershell
python -m app.cli storage verify-integrity
python -m app.cli backup create --target dev --type pre_migration --pin
$id = Read-Host "New backup ID"
python -m app.cli backup verify $id
```

Only after independent approval for isolated restoration, with a verified recovery set and private paths outside Git, use a new database and empty storage target. Stop on any failed check.

```powershell
$env:SIRIUSOS_USE_TEST_DB = "1"
$id = Read-Host "Verified backup ID"
$root = Read-Host "New private rehearsal directory"
if (Test-Path $root) { throw "Target exists" }
New-Item -ItemType Directory $root | Out-Null
$db = "siriusos_rehearsal_" + [guid]::NewGuid().ToString("N")
python -m app.cli backup restore $id --target-db-host 127.0.0.1 --target-db-port 5436 --target-db-name $db --create-target-db --target-storage-root (Join-Path $root "vault") --target-env test --verify-app-smoke --report-out (Join-Path $root "report.json")
```

Review the smoke report. Configure the test database and storage explicitly for the intended disposable target before any Alembic command. Never migrate the owner's database during verification. Provision a separate synthetic test cluster for normal tests following [the local integration guide](docs/backend/LOCAL_FULL_STACK_OPERATIONS.md). Node 24.16.0 and npm 12.0.1 match the audited frontend setup.

## Rebuild the environment

Work in a new checkout. Review package scripts before installation. Use the same PowerShell session for the checks below.

```powershell
npm ci
Set-Location backend
py -3.11 -m venv .venv
. .\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

For the standalone frontend, run npm run dev at the repository root in another terminal. Use a disposable browser profile. The integrated rehearsal below uses its own ports.

## Checks and startup

Run schema changes and tests only after confirming a disposable target and a verified restore point. Run checks first.

```powershell
$env:SIRIUSOS_USE_TEST_DB = "1"
python -m alembic -x target=test current
python -m alembic -x target=test upgrade head
python -m alembic -x target=test check
python -m pytest -q
```

Continue with the following commands after resolving the prerequisites above.

```powershell
Set-Location ..
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/local_integration.ps1 -Action start
Invoke-RestMethod http://127.0.0.1:8417/api/v1/health
```

## Next development task

Run npm test and npm run build at the root. Reproduce the first-time setup failure in src/features/auth/__tests__/authFlows.test.tsx with a disposable profile. Check login at 127.0.0.1:4175 and verify both storage and database readiness before a migration rehearsal.

## Verification and troubleshooting

PARTIALLY VERIFIED. The development branch, source object, tracked paths and available implementation were inspected. The development tree matched the audited main tree before documentation. VERIFIED for npm run build and the repository security gate on main using existing frontend dependencies. FAILED for npm test with 60 passing and one first-time setup flow failure. No backend migration, owner login or database recovery was executed. All other installation, service, data recovery and test steps are DOCUMENTED BUT NOT EXECUTED. If a file is missing, compare git ls-tree -r --name-only HEAD with the expected path and check the private manifest. On version conflicts, compare the active runtime and dependency pins before changing any lockfile. Preserve the failing copy and diagnostic output privately.
