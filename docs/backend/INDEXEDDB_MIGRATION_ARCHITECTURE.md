# Migration architecture

The source is database siriusos-db version 1. One read-only transaction covers workspace keys snapshot, preferences and meta plus the blobs cursor. The independent extractor aborts unexpected upgrades. Theme persistence mirrors preferences. The live focus timer, cookies and authentication markers are outside the capture.

The archive fingerprint covers structured payloads and binary digests. Inventory queries use a read-only repeatable-read transaction. The test importer records preparation, stages validated bytes, acquires destination locks and inserts relational rows in dependency order. The database transaction also publishes the completed ledger state. A test-only CLI is the current execution boundary.


The import planner validates reference ownership, foreign keys, identifiers, dependency cycles, property definitions, custom views and source uniqueness. The reconciliation pass independently reads persisted tables by key, compares the source projection and typed cells, and opens the actual content-addressed objects for SHA-256 verification. A mismatch aborts the logical transaction. Source and verifier share the declarative field mappings. A separate destination fingerprint guards against subsequent changes to generated fields and extra rows.

An isolated HTTP rehearsal is available only when a test explicitly mounts its router. Migration staging checks the actual retained bytes and largest expected object against the configured maximum. Each incoming object still needs the ordinary slot lock, a durable serialized reservation, free disk space, media and digest verification and publication under the physical quota. The ordinary upload path retains its conservative slot threshold.
