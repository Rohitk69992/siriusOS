# Migration recovery and rollback

## Phase 2.8 integration

The isolated rollback command rejects operational authority receipts. Preserve the latest server writes and use an alternate recovery destination. See [the recovery boundary](LOCAL_FULL_STACK_OPERATIONS.md#recovery-boundary).

The test harness uses a fresh browser context, recreates records with insert-only writes and compares the re-exported fingerprint. The separate PostgreSQL rehearsal creates a custom-format dump, restores it to a fresh disposable database and verifies the owner password hash, session binding and attachment reference.

A failed relational transaction rolls back its inserts. Prepared files can survive. Inspect the private vault with the Phase 2.4 reconciliation dry run before considering cleanup. Retry with the same source and vault. A completed ledger row identifies a previous import. Subsequent edits require independent reconciliation. For an isolated rehearsal that started with an empty workspace, append the explicit flag `--rollback-isolated-run` to the original execution command only after verifying the private archive, origin and expected fingerprint. A transaction locks the reviewed workspace tables and compares the complete destination fingerprint and referenced binaries against the completed ledger entry. A mismatch stops the operation. An unchanged run can be removed in reverse dependency order. Physical objects and the ledger remain available for inspection. Mixed-destination rollback is unsupported. Retain the original browser profile, source archive and matched destination recovery copy.


A dedicated PostgreSQL transaction owns the worker advisory lock across physical preparation and logical commit. A second execution or rollback fails while that lock is held. When a worker exits the database releases its locks. Refresh preview before resuming a preparing run because already published objects can change the destination digest. Completed replay verifies the recorded fingerprint and reads back the source projection, typed cells and file bytes. Rollback keeps the import ledger and physical objects. Review retained bytes with the private storage maintenance commands.
Mutating inspection and physical deletion acquire a shared PostgreSQL advisory lock before touching files. While a migration or Phase 2.7 backup owns the exclusive worker or `siriusos:backup:deletion_hold` lock, those operations fail or defer cleanly and must be retried later. Read-only inspection remains available. See [`BACKUP_OPERATIONS_AND_DR_RUNBOOK.md`](BACKUP_OPERATIONS_AND_DR_RUNBOOK.md) for pre-migration recovery point procedures.

## Replacement authority after activation

Stop and fence all former writers, including restarted services and schedulers. Preserve the original vault and cluster. Identify the activated snapshot and the newest proven recovery point. Record every possible loss since that point and reconcile any newer accessible records before deciding. A local command cannot fence another machine or discover unreported writes. Stop if fencing, provenance or acceptable loss cannot be established.

Restore a pinned, encrypted, restore-verified point to an empty alternate cluster and private vault per the [DR runbook](BACKUP_OPERATIONS_AND_DR_RUNBOOK.md). Preserve the original environment label, primary destination and key. Keep services stopped. In a separate private configuration select only the replacement on 127.0.0.1, port 10000–65535, database matching [a-z][a-z0-9_]{0,46}_recovery and siriusos_app. Check the original approved snapshot and selected backup ID independently. From backend, only with explicit authorization for the development replacement, set the matching environment and SIRIUSOS_USE_TEST_DB=0. Use the virtual environment Python as $py.

~~~powershell
& $py -m app.cli.recovery_authority review --target development --snapshot $snapshot --backup $backupId
# Separate owner approval after inspection
& $py -m app.cli.recovery_authority reassign --target development --snapshot $snapshot --backup $backupId
~~~

For an isolated test replacement use test and SIRIUSOS_USE_TEST_DB=1. The command holds the destination lock and checks the catalog, encrypted proof, source destination, environment, schema, restored data, session revocation audit and every published object. It requires one activated predecessor. Database advisory and table locks exclude concurrent changes. A different vault or database invalidates the former receipt. Only enter FENCED REASSIGN followed by the exact reviewed digest after fencing and explicit acceptance. Any mismatch requires investigation. Reassignment updates the import receipt and audit in one transaction without changing the owner or replaying IndexedDB.

Start only the replacement with server mode and the original approved snapshot. Sign in again, compare pre- and post-activation content and files, verify a new controlled write after restart, then create and restore-verify a fresh encrypted point. Keep prior systems fenced and preserve recovery sets. On failure stop services and isolate the copy.
