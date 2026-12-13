# Migration operations

Use synthetic data only. From the repository root run the following with exclusive test-cluster access.

```powershell
powershell -ExecutionPolicy Bypass -File infrastructure/manage_local_pg.ps1 -Action start -Mode test
$env:SIRIUSOS_USE_TEST_DB = '1'
Set-Location backend
& .\.venv\Scripts\python.exe -m alembic -x target=test current
& .\.venv\Scripts\python.exe -m alembic -x target=test check
& .\.venv\Scripts\python.exe -m pytest tests/test_migration_source.py tests/test_migration_archive.py -q
& .\.venv\Scripts\python.exe tests/migration_rehearsal.py
```

The source export control is under Storage and Data. Record the displayed fingerprint privately. Use Check for workspace changes immediately before a rehearsal. If it differs, capture and verify a new archive. Confirm the exact origin and profile. For a synthetic archive use the following in the backend directory. Supply a new private test vault outside the repository and review the source fingerprint independently.

```powershell
& .\.venv\Scripts\python.exe -m app.cli.migration_archive $archive
& .\.venv\Scripts\python.exe -m app.cli.migration_inventory $archive
& .\.venv\Scripts\python.exe -m app.cli.migration_rehearsal $archive --expected-origin $origin --expected-snapshot $snapshotId --test-vault $vault
```

The [development upgrade procedure](FILE_STORAGE_OPERATIONS.md) requires a separate approval. Use the [private dump procedure](PHASE_2_4_FINAL_CLOSURE.md) and verify a restored copy before any upgrade.
