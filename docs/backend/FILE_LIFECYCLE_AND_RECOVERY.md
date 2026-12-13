# Lifecycle and recovery

```mermaid
stateDiagram-v2
  [*] --> pending: Reserve digest
  pending --> ready: Verify and commit
  ready --> missing: Absent file
  ready --> corrupted: Failed integrity
  ready --> pending_deletion: Last reference purged
  pending_deletion --> [*]: Successful cleanup
  pending_deletion --> pending_deletion: Retry after filesystem error
```

```mermaid
flowchart LR
  Active -->|DELETE| Trash
  Trash -->|Restore after verification| Active
  Trash -->|Individual versioned purge| Count{Any reference remains?}
  Count -->|Yes including Trash| Keep[Keep shared object]
  Count -->|No| Queue[Commit pending deletion]
  Queue --> Remove[Attempt physical removal]
  Remove -->|Failed| Retry[Review retry-deletions]
  Scan[Dry-run reconciliation] --> Pending[Inspect pending states]
  Scan --> Unknown[Preserve unknown objects for investigation]
```

Bulk empty skips attachments. A logical purge may finish before physical removal succeeds. Never infer a safe deletion from active library counts alone. Stop writes and review the dry run before any apply. Preserve evidence and a consistent recovery copy before destructive work.

| Observation | Operator decision |
|---|---|
| Interrupted publication | Check references and hash. Retry can promote verified referenced bytes. Unreferenced pending rows without bytes can be removed. Verified unreferenced bytes age out after the retention interval on apply. |
| Missing, corrupt or unexpected object | Isolate access, check the selected root and restore only from a trusted matching copy. No automated reconstruction. |
| Pending deletion | Resolve open handles and permissions. Retry checks references under the publication lock. |
| Stale part or expired reservation | Quiesce uploads and review `clean-staging`. |
| Quarantine | Investigate reason and expiration. `clean-quarantine` handles expired material. No automatic release to readers. |

See [operations](FILE_STORAGE_OPERATIONS.md) for dry runs. Applying reconciliation changes both persistent records and files. Database rollback cannot recover an unlinked file. When `guard_physical_cleanup()` observes an active `siriusos:backup:deletion_hold` lock, `finalize_pending_deletion()` defers physical object unlinking cleanly while database backup consistency holds remain active; see [`BACKUP_ARCHITECTURE.md`](BACKUP_ARCHITECTURE.md).
