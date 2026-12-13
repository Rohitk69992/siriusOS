# Migration ZIP profile

The migration profile uses siriusos-backup-zip version 2 and workspace schema 2. The ordinary version 1 restore UI cannot load it. The manifest identifies the origin, database and schema versions, export time, record counts and SHA-256 checksums. The snapshot ID hashes the compact sorted list of path and checksum pairs. Each object path uses its lowercase SHA-256 digest. blobs.json binds source IDs and storage metadata to those paths. workspace.json, preferences.json and meta.json preserve source documents. undefined.json distinguishes explicit undefined properties from null.

The exporter accepts at most 4096 blobs and 128 MiB aggregate blob bytes. Structured entries have a 32 MiB cap each. The reader accepts stored entries only and caps expanded input at 230 MiB. Archive contents are private and unencrypted.
