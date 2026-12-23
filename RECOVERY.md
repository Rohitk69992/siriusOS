# SiriusOS recovery for Windows

Archived 2026-12-23 from https://github.com/Rohitk69992/siriusOS. This guide is on phase4-production-deployment. Its pre-guide tree is 318e25931ee9d6bd34a0b4854ea6b6f26c6040aa. Preserve the exact local frontend on phase3-ui-redesign at b0392e074302a7fac0673f94d80eeb58e3e76d52. For the merged deployment work use phase4-production-deployment at 318e25931ee9d6bd34a0b4854ea6b6f26c6040aa or main at 855265d3e23ceb51d619c07362608e342e2b2ade. These include the later dependency fix. Historical phase2-backend is an earlier implementation.

The React workspace and FastAPI service implement owner authentication, CSRF protection, sessions, PostgreSQL migrations, object storage and encrypted recovery. The earlier authFlows.test.tsx first-time setup failure needs a fresh run. No model or dataset is needed. Six local encrypted sets passed integrity and dump catalog checks. The latest covered six stored objects at inspection. A fresh database restore, post-backup changes, independent key access and off-device coverage remain unverified.

## Prepare a new checkout

Use Windows, Git, PowerShell 7, CPython 3.11, Node 24 with npm and PostgreSQL 18 including psql, pg_restore and pg_dump on PATH. Choose a new parent directory. Keep the guide at the tip and confirm the source is an ancestor.

~~~powershell
$ErrorActionPreference = 'Stop'
git clone --branch phase4-production-deployment https://github.com/Rohitk69992/siriusOS.git sirius-recovery
if ($LASTEXITCODE) { throw 'Clone failed' }
Set-Location sirius-recovery
git merge-base --is-ancestor 318e25931ee9d6bd34a0b4854ea6b6f26c6040aa HEAD
if ($LASTEXITCODE) { throw 'Unexpected source' }
git switch -c resume/rehearsal
.\scripts\recover_siriusos.ps1 -Mode Check
# Review prerequisites before installing in this fresh checkout
.\scripts\recover_siriusos.ps1 -Mode Bootstrap -ApproveInstall
~~~

## Recover private settings

Keep the backup catalog, encrypted sets, private environment and key outside Git. Compare the complete set against the separately trusted manifest. Obtain the matching key from independent escrow. Rebuild .local/siriusos.env privately and load the same settings into this PowerShell process via your secret manager. Review the example files and backend configuration for branch-specific defaults.

`SIRIUSOS_DB_HOST`, `SIRIUSOS_DB_PORT`, `SIRIUSOS_DB_NAME`, `SIRIUSOS_DB_MIGRATION_USER`, `SIRIUSOS_DB_MIGRATION_PASSWORD`, `SIRIUSOS_DB_APP_USER`, `SIRIUSOS_DB_APP_PASSWORD`, `SIRIUSOS_TEST_DB_HOST`, `SIRIUSOS_TEST_DB_PORT`, `SIRIUSOS_TEST_DB_NAME`, `SIRIUSOS_TEST_DB_MIGRATION_USER`, `SIRIUSOS_TEST_DB_MIGRATION_PASSWORD`, `SIRIUSOS_TEST_DB_APP_USER`, `SIRIUSOS_TEST_DB_APP_PASSWORD`, `SIRIUSOS_STORAGE_ROOT`, `SIRIUSOS_BACKUP_ROOT`, `SIRIUSOS_BACKUP_KEY_FILE`, `SIRIUSOS_CSRF_SECRET_KEY`, `SIRIUSOS_ENVIRONMENT`, `SIRIUSOS_USE_TEST_DB`, `SIRIUSOS_WORKSPACE_MODE`, `SIRIUSOS_APPROVED_SNAPSHOT`.

Use fresh, distinct test roles and a dedicated PostgreSQL 18 test server with no production connections. Supply SIRIUSOS_RESTORE_ADMIN_PASSWORD, SIRIUSOS_RESTORE_MIGRATION_PASSWORD and SIRIUSOS_RESTORE_APP_PASSWORD through the secret manager. The isolated admin must be able to create roles and databases. Generate a new CSRF secret. Keep the old credentials recoverable until owner login works. Use only a trusted local backup copy. The helper checks envelope consistency, not authenticity.

## Verify before restoring

Run from repository root. Enter full local paths. Use the latest complete ID from the private catalog.

~~~powershell
$root = Read-Host 'Backup root containing backups and catalog'
$key = Read-Host 'Separate key file'
$id = Read-Host 'Verified backup ID'
.\scripts\recover_siriusos.ps1 -Mode Check -BackupRoot $root -KeyFile $key -BackupId $id -EnvFile .\.local\siriusos.env
Set-Location backend
$py = '.\.venv\Scripts\python.exe'
& $py -m app.cli.backup verify $id --backup-root $root --key-file $key --environment development
if ($LASTEXITCODE) { throw 'Stop before restore' }
~~~

Perform the next write only in an approved isolated rehearsal. Confirm the port belongs to an empty test cluster. The source backup environment and destination test environment are distinct.

~~~powershell
$port = [int](Read-Host 'Isolated local PostgreSQL port')
$admin = Read-Host 'Isolated admin role'
$dir = Read-Host 'New private rehearsal parent directory'
if (Test-Path -LiteralPath $dir) { throw 'Choose a new directory' }
New-Item -ItemType Directory -Path $dir -ErrorAction Stop | Out-Null
$target = 'sirius_dr_' + [guid]::NewGuid().ToString('N').Substring(0,12)
$argsRestore = @('restore',$id,'--backup-root',$root,'--key-file',$key,
  '--target-db-host','127.0.0.1','--target-db-port',$port,'--admin-user',$admin,
  '--target-db-name',$target,'--create-target-db','--target-env','test',
  '--target-storage-root',(Join-Path $dir 'vault'),'--verify-app-smoke',
  '--report-out',(Join-Path $dir 'verification.json'))
& $py -m app.cli.backup @argsRestore
if ($LASTEXITCODE) { throw 'Preserve the report and inspect the isolated target' }
Set-Location ..
~~~

Check the report, migration revision, owner login, session revocation, record counts, attachments and object hashes. Use a separate disposable database for automated tests. Never run tests against restored personal data. Review the integration script's environment and target before starting a development instance.

~~~powershell
npm test
npm run build
Push-Location backend
try {
  $env:SIRIUSOS_USE_TEST_DB='1'
  .\.venv\Scripts\python.exe -m pytest -q
} finally { Pop-Location }
# In a new shell at the root with isolated development settings loaded
.\scripts\local_integration.ps1 -Action start
Invoke-RestMethod http://127.0.0.1:8417/api/v1/health
~~~

Next, resolve the authentication test and repeat the restore with escrowed credentials on a second machine. Retain all originals until both checks pass.
