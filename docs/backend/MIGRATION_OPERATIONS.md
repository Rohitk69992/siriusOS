# Migration operations

## Phase 2.8 integration

The original test-only rehearsal remains available. The [reviewed offline procedure](LOCAL_FULL_STACK_OPERATIONS.md) uses a separate command, a frozen source and distinct migration and activation approvals.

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
$arguments = @('-m', 'app.cli.migration_rehearsal', $archive, '--expected-origin', $origin, '--expected-snapshot', $snapshotId, '--test-vault', $vault)
$plan = & .\.venv\Scripts\python.exe @arguments --preview
if ($LASTEXITCODE -ne 0) { throw 'Preview failed' }
# After reviewing inventory, source freshness, recovery and the private destination
& .\.venv\Scripts\python.exe @arguments --approval $plan
```

The [development upgrade procedure](FILE_STORAGE_OPERATIONS.md) requires a separate approval. Use the [private dump procedure](PHASE_2_4_FINAL_CLOSURE.md) and verify a restored copy before any upgrade.

## Reviewing and recovering a synthetic rehearsal

On Storage and Data, locate Private migration archive, verify the profile, type the exact displayed Source origin and choose Download migration archive. Record Snapshot SHA-256 separately. Verify recovery in an empty browser context before authorizing import. The automated harness performs this for synthetic fixtures only. Never restore over the source profile.

In the examples above, set $archive to the private ZIP path, $origin to the exact source origin, $snapshotId to the independently recorded fingerprint and $vault to an isolated absolute path outside the checkout. Use the same vault throughout. The archive is unencrypted. Allow separate space for the original, recovery copy, database dump, restored database and staged ZIP. On the vault filesystem reserve at least the configured free-space floor plus additional unique bytes plus the largest object. Published bytes plus additional unique bytes must fit quota. Allow extra space for database growth and concurrent reservations. Reject any unexplained discrepancy.

Stop on an occupied workspace, invalid mapping, inconsistent object, changed browser fingerprint or capacity warning. Keep both sides intact. Inspect duplicate IDs, URLs and definitions before deciding which source to correct. Re-export and re-preview any correction. Do not clear the destination to resolve a conflict. The inventory command alone checks metadata. Preview also checks vault bytes.

If interrupted during preparation, rerun inventory, preview again and review the new plan. For a completed run, repeating the approved execution checks the actual rows and files before reporting already imported. A later edit stops replay or rollback. After a successful isolated rehearsal, the following explicit command removes only an unchanged run from the originally empty logical destination. It retains physical objects for private review.

```powershell
& .\.venv\Scripts\python.exe @arguments --rollback-isolated-run
```

A rolled-back identity is terminal. Use a fresh isolated destination for another rehearsal. The CLI cannot execute a personal import. Neither the rehearsal flag nor a successful test is authorization to change the development schema or switch providers.

A private staging directory can contain the incoming HTTP ZIP, interrupted parts and the next object. Preview checks the configured staging ceiling against current usage plus the largest incoming object. If blocked, review storage maintenance findings and reservation expiry before retry. Never manually delete pending objects or clear the workspace.

The [capacity review](PHASE_2_6_REVIEW.md#migration-scalability) measures structured batching and independent readback. Statement batches share one logical transaction. Existing archive, staging and approval limits remain in force.

Before any authorized Phase 2.8 personal workspace migration executes, retain independent browser `.zip` exports alongside a pinned server recovery point (`python -m app.cli backup create --type pre_personal_migration --pin`); Phase 2.7 backup workers and Phase 2.5/2.8 migration workers coordinate exclusively on `siriusos:migration:worker` so neither runs concurrently with the other.

## Phase 2.8 capacity and authority

Archive v2 uses stored ZIP entries and supports workspace schemas 0–2. Limits are 4,096 binary records, 128 MiB per binary, 512 MiB logical binary data, 32 MiB per structured entry, 672 MiB expanded and 680 MiB for the offline CLI archive. The test HTTP rehearsal keeps its separate 240 MiB request ceiling. The vault also enforces its configured per-file limit (default 50 MiB), quota, staging and free-space reserve.

Use [inventory and approval gates](LOCAL_FULL_STACK_OPERATIONS.md) first. One read-only IndexedDB transaction captures records and immutable Blob handles. Hash and emit one binary at a time into stored ZIP parts with fflate. The final Blob, browser backing store, JSON and source recovery reader still need space. Do not assume constant memory or safety at the configured ceiling. See [measured workloads](PHASE_2_8_REVIEW.md). A changed archive invalidates review. The publisher verifies the open archive around streaming and commits reconciliation, completion and receipt together. Preserve interrupted preparation for inspection. Never retry against a dirty destination.
