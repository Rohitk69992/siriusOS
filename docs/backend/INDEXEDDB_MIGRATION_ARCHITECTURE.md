# Migration architecture

The source is database siriusos-db version 1. One read-only transaction covers workspace keys snapshot, preferences and meta plus the blobs cursor. The independent extractor aborts unexpected upgrades. Theme persistence mirrors preferences. The live focus timer, cookies and authentication markers are outside the capture.

The archive fingerprint covers structured payloads and binary digests. Inventory queries use a read-only repeatable-read transaction. The test importer records preparation, stages validated bytes, acquires destination locks and inserts relational rows in dependency order. The database transaction also publishes the completed ledger state. A test-only CLI is the current execution boundary.
