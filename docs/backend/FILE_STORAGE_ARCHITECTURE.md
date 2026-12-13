# Private file storage

[Operations](FILE_STORAGE_OPERATIONS.md) · [HTTP contract](FILE_STORAGE_API_CONTRACTS.md) · [Security](FILE_STORAGE_SECURITY_MODEL.md) · [Recovery](FILE_LIFECYCLE_AND_RECOVERY.md)

The normal library still reads IndexedDB. The server client and isolated browser harness exercise a separate store. No automatic import or fallback connects the two.

```mermaid
flowchart LR
  UI[Workspace] --> IDB[(IndexedDB)]
  IDB -. Future approved migration .-> API
  Client[Authenticated client] --> API[FastAPI owner guard]
  API --> DB[(PostgreSQL)]
  API --> Stage[Private staging]
  Stage --> Validate[SHA-256 and format validation]
  Validate --> Q[Restricted quarantine]
  Validate --> Objects[Immutable local objects]
  DB --> A[Logical attachments]
  A -->|many to one| F[File objects]
  F -->|canonical key| Objects
```

The workspace entity ID identifies an attachment. Tags, collection, display name, favorite, version, Trash state and reading progress belong to that record. Multiple records can refer to the same bytes. The file object stores SHA-256, length, MIME type, integrity state and a relative key. For digest `abcdef...` the key is `objects/ab/cd/<full digest>`. Client names never select directories.

```mermaid
sequenceDiagram
  participant C as Browser
  participant A as API
  participant P as PostgreSQL
  participant D as Private disk
  C->>A: Multipart upload
  A->>A: Owner, CSRF, origin, media and size guards
  A->>P: Reserve capacity
  A->>D: Stream bounded blocks and hash
  A->>A: Validate completed file
  A->>P: Serialize publication and check identity
  alt New digest
    A->>P: Record pending object
    A->>D: Link staged file without overwrite
  else Existing digest
    A->>D: Verify existing object
  end
  A->>P: Complete metadata and idempotency record
  A->>D: Close and remove temporary file
  A-->>C: 201 with attachment and version
```

Filesystem operations and database commits have different failure boundaries. A successful link does not prove the logical transaction committed. Recovery uses database states, references and verified bytes. A future backup must coordinate metadata and objects at one consistent point. Copying PostgreSQL alone omits documents. No backup scheduler, power-loss guarantee or distributed filesystem support is provided.

Before emitting a full or partial content response, the server checks the stored length and SHA-256 digest on the same open descriptor used for delivery. Reader slots bound simultaneous verification. HEAD and conditional requests incur the same integrity check. An unhealthy object returns HTTP 503 and retains its logical attachment metadata. Recovery requires verified original bytes. See [closure measurements](PHASE_2_4_FINAL_CLOSURE.md).

Phase 2.6 uses response reads of at most 256 KiB while preserving full-object verification on the same descriptor for every range. See [delivery costs and guarantees](PHASE_2_6_REVIEW.md#storage-and-integrity).

Phase 2.7 coordinates consistent snapshots between `file_objects` and content-addressed disk objects using `FileLock(publish.lock)` plus the PostgreSQL `siriusos:backup:deletion_hold` advisory lock enforced in `guard_physical_cleanup()`, preventing physical deletion from racing an in-progress backup capture; see [`BACKUP_ARCHITECTURE.md`](BACKUP_ARCHITECTURE.md).
