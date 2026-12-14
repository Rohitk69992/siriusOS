# Local full-stack operations

The commands in the first section use a disposable test workspace. The owner procedure is a gated runbook. Its engineering evidence comes from synthetic accounts and disposable clusters. No command below authorizes a personal operation.

## Isolated Windows workflow

Use a private PostgreSQL configuration as described in [local setup](LOCAL_DATABASE_SETUP.md). Confirm the test database is siriusos_test on loopback port 5436. Use a dedicated synthetic browser profile. The automated tests erase test tables. They must have exclusive use of the cluster. Close the manual app before running tests.

From the repository root, in PowerShell, use the following commands. Start requires an initialized test cluster. It never runs Alembic.

```powershell
powershell -ExecutionPolicy Bypass -File scripts/local_integration.ps1 -Action status
powershell -ExecutionPolicy Bypass -File scripts/local_integration.ps1 -Action start
```

For initial provisioning only, follow [storage operations](FILE_STORAGE_OPERATIONS.md) to check and prepare the test schema. The application requires revision 0006. For the automated workflow, no account setup is needed. The harness supplies short-lived credentials to the test process.

```powershell
powershell -ExecutionPolicy Bypass -File scripts/local_integration.ps1 -Action test
```

For interactive use, provision a synthetic test owner through the existing authentication setup. Run the backend in one foreground terminal. Run readiness and the frontend in another. The wrapper selects the isolated vault under LocalAppData, checks the application role, binds only to loopback and leaves busy ports alone.

```powershell
powershell -ExecutionPolicy Bypass -File scripts/local_integration.ps1 -Action backend
# Second PowerShell terminal at the repository root
powershell -ExecutionPolicy Bypass -File scripts/local_integration.ps1 -Action readiness
powershell -ExecutionPolicy Bypass -File scripts/local_integration.ps1 -Action frontend
```

Open http://127.0.0.1:4175/login and unlock the synthetic account. Readiness checks http://127.0.0.1:8417/api/v1/health. Confirm database and storage are both healthy. Lock the workspace, stop Vite and Uvicorn with Ctrl+C in their own terminals, then use one of the following commands. After restart, run backend, readiness and frontend again.

```powershell
powershell -ExecutionPolicy Bypass -File scripts/local_integration.ps1 -Action stop
powershell -ExecutionPolicy Bypass -File scripts/local_integration.ps1 -Action restart
```

## Owner preparation requires separate approval

1. Record the exact browser profile and source origin, including scheme, host and port. An empty view on a different origin is a different workspace. Stop all other clients. In the original profile use Storage and Data to download a full recovery ZIP and a private migration ZIP. Keep independent copies and the displayed snapshot digest outside Git. The migration archive contains plaintext. Check the digest again immediately before freezing. Verify recovery in an empty profile as described in [migration operations](MIGRATION_OPERATIONS.md).
2. Verify compatibility with the offline reader. Archive v2 uses stored ZIP entries and supports workspace schemas 0–2. Limits are 4,096 binary records, 128 MiB per binary, 512 MiB logical binary data, 32 MiB per structured entry, 672 MiB expanded and 680 MiB for the offline CLI archive. The test HTTP rehearsal keeps its separate 240 MiB request ceiling. The vault also enforces its configured per-file limit (default 50 MiB), quota, staging and free-space reserve. Stop on failure. Never split relational data into partial imports.
3. Establish private primary and secondary destinations, an external protected key file and a separately recoverable key copy. Follow the [backup and recovery procedure](BACKUP_OPERATIONS_AND_DR_RUNBOOK.md). A configured path or successful backup alone is insufficient. Verify the encrypted set, restore it into a newly provisioned disposable database and empty vault, inspect reconciliation and validate the existing owner login. Do not use a live database as a restore target.
4. Inspect the genuine revision only under separate authorization. Before any upgrade, obtain a pinned pre_migration recovery point, restore it and rehearse the upgrade on a copy. Follow the [development upgrade procedure](FILE_STORAGE_OPERATIONS.md). Do not start the integrated app on an older schema. Never run automated tests against the personal database.
5. Obtain explicit approval for the source freeze. Close all other tabs, wait for saves and navigate the authenticated tab to /migration-preparation.html at the exact original Vite origin. Enter the origin and reviewed fingerprint. Only after validating recoverability, use the displayed freeze confirmation. This commits a version-only IndexedDB upgrade, leaving both stores and their data intact. A previously open client blocks preparation. A version 1 client cannot reopen the frozen source. There is no in-place downgrade. Keep the final downloaded ZIP separate and verify its fingerprint and recovery again.
6. End all owner sessions, stop application workers and pause writers. Resolve any outstanding bootstrap or upload reservations. Create and restore-verify a fresh pinned pre_personal_migration set. The target must have exactly one existing owner, no workspace records or preferences, and an empty vault. An occupied target is a conflict. Do not erase it to satisfy the check.

## Reviewed import and readback

The following syntax is for a future authorized operator. In an isolated rehearsal the test harness supplies its own paths and profile. For personal use the admin process requires explicit development settings, SIRIUSOS_USE_TEST_DB=0, loopback port 5435, database siriusos, an application DML role, revision 0006, and private absolute storage, backup and key paths. The staging area and the archive also need private permissions. Keep all values out of shell history and logs. The examples assume the operator has supplied the variables in a private session. Run them from backend.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -m app.cli.migration_archive $archive
$identity = @('--target','development','--archive',$archive,'--origin',$origin,'--snapshot',$snapshot,'--backup',$backupId)
& $py -m app.cli.personal_migration preview @identity
```

Compare the exact origin, snapshot, target database, schema, vault location, approved backup ID, record counts and file counts with the source inventory. The digest includes the complete archive hash, manifest, target identity, destination contents, storage identity, encrypted backup manifest and empty-only conflict policy. Keep the result private. A changed digest requires a new review. In a separate owner-approved step, run the import and enter IMPORT followed by the previously reviewed digest at the interactive prompt.

```powershell
& $py -m app.cli.personal_migration import @identity
```

The import checks the review again, records a durable run, publishes verified objects, reconciles relational records and files and records the review receipt in the same transaction before commit. On interruption, keep writers stopped, preserve both backups, the original profile, vault and import log. Inspect preparing and completed states before any further action. Do not rerun over a partially prepared operational target. The rehearsal rollback command is restricted to the isolated database.

For readback set SIRIUSOS_WORKSPACE_MODE to server-review in both terminals and SIRIUSOS_APPROVED_SNAPSHOT to the reviewed digest of the source snapshot in the backend terminal. Keep the isolated proxy flag unset. Use the approved private environment. In the backend terminal start Uvicorn as shown below. In a separate repository-root terminal use the corresponding Vite command with the original loopback host and port. Preserve the original allowed origin.

```powershell
& $py -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
# Second terminal at the repository root
npm run dev -- --host $sourceHost --port $sourcePort --strictPort
```

Check /api/v1/health through Vite. Unlock the existing owner, inspect notes, revisions, equations, file bytes, typed data and relationships. The review profile denies workspace writes. In the original browser profile use /migration-preparation.html to download a fresh matching frozen archive after readback. End the session and stop both services. Assign the second file path to $recheck. The CLI checks the frozen version, origin, post-import export time, authenticated session evidence, workspace fingerprint and independent reconciliation.

```powershell
& $py -m app.cli.personal_migration review @identity --recheck $recheck
# Only after distinct cutover approval
& $py -m app.cli.personal_migration activate @identity --recheck $recheck
```

Enter ACTIVATE followed by the reviewed cutover digest only when approved. Use server in both terminals with the same approved snapshot. Verify a write, refresh, stop and restart the services, and compare the saved work. Make and restore-verify a new encrypted backup immediately. Retain the original frozen profile, recovery archives and pre-migration point.

## Recovery boundary

Before activation, preserve the imported state and investigate any mismatch against the frozen source. Restoration of the original source must use a separate blank profile. After activation, stop writes and capture the latest available database and vault first. Restore into a clean alternate destination. Compare the recovered copy with all newer writes before any separately approved repair. Receipts bind the database and vault identities and cannot simply be copied to a replacement target. A changed identity needs a reviewed reassignment procedure. Never switch back automatically, delete browser data, downgrade a populated schema, overwrite a newer workspace or prune recovery copies during investigation.

## Inventory before any personal operation

The health command above checks service availability. For metadata inventory, from backend with the isolated test profile and private synthetic configuration use the following.

~~~powershell
$env:SIRIUSOS_ENVIRONMENT='test'
$env:SIRIUSOS_USE_TEST_DB='1'
& ./.venv/Scripts/python.exe -m app.cli.readiness --target test
~~~

Obtain separate permission even for genuine read-only inspection. Only then use a clean terminal with the existing development configuration, development environment, explicit SIRIUSOS_USE_TEST_DB=0 and --target development. Confirm the exact original browser profile, host, scheme and port. Use only the inventory control on /migration-preparation.html. Record schema and database versions, record totals and logical and unique bytes privately. Missing figures remain unknown. Never open a frozen profile with a writer.

The CLI checks the loopback application identity in a read-only transaction, revision, owner presence, private path access, markers, key readability, free space and cached pinned restore verification. Missing or unverified evidence blocks progression. Cached status does not establish fresh recoverability. Budget for source copies, staging, vault, database, encrypted points and a separate restoration. Do not extrapolate from ZIP size alone.

Obtain distinct approvals for source protection and freeze, destination preparation including any schema upgrade after a pinned verified pre_migration point, protected publication after preview and verified pre_personal_migration recovery, and activation after readback and a fresh matching export. Key creation, scheduling, retention and emergency reassignment require their own decisions. See [replacement recovery](MIGRATION_RECOVERY_AND_ROLLBACK.md).
