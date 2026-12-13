# Phase 2.5 migration engineering review

## Scope and decision

December 13, 2026. Work resumed on phase2-backend at d22ddaa. IndexedDB remains authoritative. No provider cutover, personal import, credential change, development upgrade, commit or push took place. Changes remain in the working tree. Alembic head and the isolated PostgreSQL target are 0006. Development was offline on port 5435. Its last recorded revision is 0004 and its present state is unconfirmed.

The supported destination is an empty synthetic workspace on siriusos_test, port 5436, using siriusos_app. The CLI and explicitly mounted rehearsal router enforce this boundary. There is no supported personal execution command. Do not point the test utilities at an owner workspace.

## Implementation retained and extended

The existing browser extractor reads workspace and blobs in one transaction. The [archive format](MIGRATION_ARCHIVE_FORMAT.md) preserves the source snapshot, metadata, preferences, optional values and verified binary contents. Restoration is insert-only in a separate browser context. The [field inventory](INDEXEDDB_MIGRATION_MAPPING.md) lists each source domain, nested record and mapping. [Architecture](INDEXEDDB_MIGRATION_ARCHITECTURE.md) describes the publication transaction.

The continuation added sparse legacy collection handling, graph validation, destination-bound approvals, cross-connection exclusion, independent readback, worker termination probes and a mixed Chromium fixture. No schema change was required. Legacy schema 0 and 1 support is conditional on recognizable fields and IDs. Archive validation alone cannot establish relational compatibility. Unknown fields, incompatible identifiers, unsafe content, ambiguous timestamps, demo records and unresolved links require review. Keep the original archive and browser profile. Removing rejected fields to force import can lose data.

## Conflicts and recovery

Inventory counts matched and differing ID-bearing rows by supplied fields. It identifies registry collisions, preference differences, normalized URLs, database names, object metadata, verified bytes, logical and additional storage and prior run state. Full graph equivalence is checked on completed replay. Any occupied logical destination blocks a fresh import, including identical records. There is no automatic merge. The planner rejects duplicate IDs, missing targets, cycles and conflicting property keys. A stale approval cannot authorize changes to the reviewed workspace or object inventory. New attempts require a fresh review after changes.

Physical objects are prepared separately under the storage protocol. Logical rows, relationships and completion share one transaction. A worker advisory lock spans preparation through finalization and excludes rollback. Mutating storage inspection and final deletion take a conflicting shared lock. An interruption can leave recoverable private bytes and a preparing ledger entry. A new preview allows retry. A completed replay verifies the destination before reporting success. Rollback requires the completed snapshot and unchanged workspace and file fingerprint. It retains authentication, physical objects and ledger history. Pre-existing logical records, including unrelated attachments, prevent initial execution.

The verifier reads actual rows, keys, relationships, timestamps, typed values and physical SHA-256 digests. It does not use imported counts as proof. It shares the source planner, so an incorrect source projection can escape both paths. See [test evidence](MIGRATION_TESTING_REPORT.md) for the measured scope and [security](MIGRATION_SECURITY_MODEL.md) for the API contract.

## Owner decision

Follow [synthetic operations](MIGRATION_OPERATIONS.md) and [recovery](MIGRATION_RECOVERY_AND_ROLLBACK.md). Before any personal use, establish source compatibility and a verified restore in isolation, confirm the actual development revision, obtain separate approval for the private backup and upgrade procedure, and review a fresh destination inventory. A reviewed personal execution path and explicit owner authorization are still required. Keep the unencrypted ZIP and matching private database and vault copies outside Git.

## Final verification and open evidence

The [test report](MIGRATION_TESTING_REPORT.md) records 96 backend tests, seven supplemental recovery and archive tests, 52 frontend tests and 14 nested browser checks passing. The live server probes interrupt PostgreSQL and Uvicorn during actual writes. The near-limit rehearsal exposed a staging cutoff after interrupted ingestion. Migration reservations now check verified object size and retained staging usage. The ordinary upload path is unchanged. Gitleaks found zero leaks. Three reviewed Bandit findings and two unpublished dependency exclusions remain documented.

The branch has 20 modified tracked files and four new source/test files, with no staged changes. The ignored engineering checkpoint is outside the public report.

Full migration certification remains open. The current fixtures establish sparse legacy import for collections, tags and preferences and representative current-schema data across all stores. They do not establish field parity for every historical record shape, every typed custom value or editor-specific math markup. The readback comparison detects destination drift but shares the source planner. A mapping omission common to both requires independent source expectations to detect. The only execution target is the isolated rehearsal. No supported procedure exists to write to a personal destination.
