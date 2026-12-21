# SiriusOS Backup Format, Authenticated Encryption & Restoration Security

**Status:** Implemented and tested on isolated PostgreSQL 18 clusters and temporary storage roots (`SIRIUSOS_USE_TEST_DB=1`).

This document specifies the `siriusos-server-backup` v1 directory format, `SRSENC01` authenticated chunked encryption, destination identity protection, restore target preflight safeguards, post-restore session normalization, and independent 57-table reconciliation.

---

## 1. Versioned Backup Set Layout (`siriusos-server-backup` v1)

Each published recovery point under `<backup_root>/backups/<backup_id>/` (typically `<YYYYMMDDTHHMMSSZ>-<hex>`) uses an explicit directory layout separating non-secret discovery metadata (`envelope.json`) from authenticated backup payloads:

```text
<backup_root>/
├── .siriusos-backup-dest.json           # Destination identity marker (UUID, role, env, deviceId)
├── catalog/
│   ├── backup-catalog.json              # Disk catalog (historical vs current verified states)
│   └── backup-attempts.json             # Authoritative attempt ledger (manual + scheduled outcomes)
├── runtime/
│   ├── backup.lock                      # Multi-process FileLock coordinator (Level 1 / Level 2 order)
│   ├── scheduler-state.json             # Last attempt/success/failure/missed-run state
│   └── disposable-recovery-targets.json # Two-factor cryptographic provenance registry for test cleanup
├── staging/                             # Private active capture staging (quarantined if crashed)
├── quarantine/                          # Failed or interrupted incomplete backup runs
└── backups/
    └── <backup_id>/
        ├── envelope.json                # Non-secret status, format/alembic version, manifest hashes, pin
        ├── manifest.senc | manifest.json
        ├── database/
        │   └── workspace.dump.senc | workspace.dump      # pg_dump -Fc -Z 6
        ├── metadata/
        │   ├── schema.json(.senc)       # Tables, columns, extensions, functions, triggers, indexes
        │   ├── roles.json(.senc)        # Role attributes & grants (excludes password hashes)
        │   ├── application.json(.senc)  # App version, Git commit, format/layout version, pg_dump version
        │   └── recovery-inventory.json(.senc) # Per-table rowCount, tableSha256, pkSha256, FileObject inventory
        └── objects/
            └── <aa>/<bb>/<sha256>(.senc) # Verified physical File Vault objects preserving deduplication
```

### 1.1 Envelope & Authenticated Manifest Model

- **`envelope.json` & Rebuilt Catalog Trust Separation:** `envelope.json` enables PostgreSQL-free inspection of existence, `alembicRevision`, `encrypted`, `keyId`, and `pinned` state. On `list --rebuild-catalog` (or missing `backup-catalog.json`), catalog reconstruction copies prior envelope fields into `historicalVerificationState` / `historicalRestoreVerified` while resetting active `verificationState = "pending"` and `restoreVerified = false`. Historical metadata never authorizes destructive retention without fresh verification.
- **Retention Fresh Verification & Error Classification:** Before deleting any backup, `apply_retention()` re-validates destination locks, inspects `backup-attempts.json` + `scheduler-state.json`, runs fresh `verify_backup_set()` over the newest backup and retained GFS points (failing closed as `verification_unavailable` on `BackupCryptoError`/missing keys without misclassifying ciphertext as corrupted, or `corrupted` on `BackupError`), requires `>= 1` retained `restoreVerified` point, and re-verifies live secondary copies if `require_secondary_copy=True`.
- **Treated as sensitive:** Even internal metadata (`schema.json`, `recovery-inventory.json`, `manifest.json`) is encrypted whenever backup encryption is enabled (`manifest.senc` / `*.json.senc`).
- **Completeness enforcement:** `verify_backup_set()` builds the exact set of expected relative paths from `manifest` (`envelope.json`, manifest itself, database dump, 4 metadata entries, and every listed object path) and fails closed on either missing files OR unexpected extra files (`unexpected_entries`).

---

## 2. Authenticated Chunked Encryption (`SRSENC01`)

Encryption is implemented natively using audited PyCA `cryptography` (`AESGCM`, `HKDF-SHA256`) and `argon2-cffi` (`Argon2id`) in [`backend/app/domains/backup/crypto.py`](../../backend/app/domains/backup/crypto.py)—no external `age`/`gpg` binary dependency is required and no proprietary ciphers are used.

```mermaid
flowchart TB
    subgraph "Secret Material (Never in Git or Backups)"
        KF["256-bit Keyfile (*.bkey, 0600 POSIX)<br/>siriusos-backup-key-v1"]
        PW["Owner Passphrase (>= 12 chars)<br/>+ 16-byte CSPRNG salt"]
    end

    KF -->|"raw-hkdf-sha256"| MK["32-byte Master Key"]
    PW -->|"Argon2id (64 MiB, t=3, p=1)"| MK

    MK -->|"SHA-256 prefix[:16]"| KID["Non-secret keyId"]
    MK -->|"HKDF-SHA256(salt=16B file_nonce, info='siriusos-backup-v1:' + entry_name)"| FK["Per-Entry 256-bit AES-GCM Key"]

    FK --> CHUNK["Chunk i (<= 1 MiB default)<br/>Nonce = big-endian (chunk_index uint64, is_final uint8, 3x00)<br/>AAD = SHA256(header) || chunk_index || is_final"]
    CHUNK --> FILE["SRSENC01 Binary Artifact<br/>Magic | header_len(4B) | canonical JSON header | chunks..."]
```

### 2.1 Tampering, Truncation, Swap & Wrong-Key Protections

- **Per-file key & entry binding:** Every artifact derives a distinct AES-256-GCM key via HKDF bound to a per-file CSPRNG `16`-byte `file_nonce` and canonical `entry_name` (`manifest.json`, `database/workspace.dump`, `objects/aa/bb/<sha256>`, etc.) plus `purpose`. Moving or renaming ciphertext between objects or substituting a different backup's dump fails AEAD verification immediately.
- **Truncated / reordered / extended stream detection:** Every chunk binds `chunk_index` and `is_final` into both the `12`-byte nonce and the `AAD` authenticated data alongside `SHA256(header_bytes)`. Truncating the final chunk (`is_final == 0` at EOF), dropping middle chunks, flipping bytes, or appending trailing bytes after `is_final == 1` triggers `BackupCryptoError` (`"Encrypted backup artifact is truncated or incomplete."` / `"Trailing bytes detected..."` / `"Decryption authentication failed..."`).
- **Key management & rotation:**
  - `generate_key_file()` rejects paths inside the Git repository, writes atomically with `0o600` POSIX permissions, and records a non-secret 16-hex `keyId`.
  - Multiple backups encrypted under older or rotated keys keep working seamlessly for verification and restore because `header.key_id` identifies which external keyfile/passphrase unlocks each backup set; wrong-key decryption fails before processing bulk chunks.
  - `backup_require_encryption` defaults to `True`; operations requiring encryption fail closed unless `--unencrypted` is explicitly supplied for non-off-site testing.

---

## 3. Verification & Destination Security

```mermaid
flowchart LR
    START["verify_backup_set(backup_dir)"] --> WALK["1. Walk tree (followlinks=False)<br/>Reject symlinks, reparse points & special files"]
    WALK --> ENV["2. Inspect envelope.json<br/>Require completionState=='completed'"]
    ENV --> MAN["3. Decrypt / Verify manifest<br/>Check storedSha256 & plaintextSha256"]
    MAN --> META["4. Authenticate 4 metadata JSON entries<br/>(schema, roles, application, recovery-inventory)"]
    META --> DUMP["5. Stream decrypt/verify workspace.dump<br/>Run pg_restore --list catalog check"]
    DUMP --> OBJ["6. Verify every object byte-by-byte<br/>Validate canonical storageKey & plaintext SHA-256 + size"]
    OBJ --> EXACT["7. Compare expected vs actual path sets<br/>Reject any extra/unrecognized files"]
    EXACT --> PASS["Verified Backup Result"]
```

### 3.1 Destination Validation Safeguards

`destinations.py` validates both primary and secondary backup roots before writing or reading:

- **No Repo or Vault Overlap:** Rejects paths inside the Git working tree, `storage_root`, `staging_root`, `quarantine_root`, PostgreSQL `.local/postgres-dev` / `.local/postgres-test`, or nested `primary == secondary` paths.
- **Symlink & Reparse Point Protection:** Walks every path component via `safe_component()` rejecting symlinks, directory junctions, and non-regular files.
- **Identity Marker Anti-Silent-Miswrite Check:** Secondary transfers validate `.siriusos-backup-dest.json` (`role == "secondary"`, `environment`, and optional pinned `SIRIUSOS_BACKUP_SECONDARY_MARKER_ID`) and do **not** implicitly create missing folders—if an external drive is disconnected, the run fails safely instead of creating an unintended local folder.
- **Synchronized Cloud Guard:** Paths containing cloud sync markers (`OneDrive`, `Dropbox`, `Google Drive`, `iCloud`, `Box Sync`, `Nextcloud`, `ownCloud`) are blocked unless initialized with `--allow-cloud-sync`.

---

## 4. Restore Preflight, Security Normalization & 57-Table Reconciliation

```mermaid
flowchart TD
    REQ["Restore Request"] --> TARGET{"Target is dev PG 5435 / siriusos<br/>or overlaps vault/backup/repo path?"}
    TARGET -->|"Yes (Phase 2.7: always blocked)"| REFUSE1["FAIL CLOSED: BackupPreflightError"]
    TARGET -->|"Isolated path"| VER["Run full verify_backup_set() + compatibility check<br/>(Alembic 0001..0006, PG major >= 18 & backup major, disk free)"]
    VER --> CLUSTER["Read-Only Cluster Preflight BEFORE any DDL:<br/>PG version, available extensions, pg_control_system(),<br/>target occupancy & two-factor disposable marker check"]
    CLUSTER -->|"Occupied without verified disposable provenance"| REFUSE2["FAIL CLOSED: Refuse overwrite / drop"]
    CLUSTER -->|"Clean new/empty DB (or verified disposable target)"| RESTORE["pg_restore --exit-on-error --single-transaction<br/>--no-owner --no-privileges + least-privilege grants"]
    RESTORE --> FILES["Stream-decrypt & atomic os.replace vault objects<br/>Verify final SHA-256 + byte size on disk"]
    FILES --> RECON1["Exact 57-table Pre-Normalization Reconciliation<br/>Schema, PL/pgSQL functions, triggers, indexes, per-table SHA-256 & FileObjects"]
    RECON1 --> NORM["Security State Normalization (unless --no-revoke-sessions)<br/>Revoke owner_sessions & bootstrap tokens; expire reservations;<br/>log security_events ('disaster_recovery_session_revocation')"]
    NORM --> RECON2["Post-Normalization Reconciliation + Storage.verify_integrity()"]
    RECON2 -->|"Optional --upgrade-to-head"| UPG["alembic upgrade head + alembic check"]
    RECON2 -->|"Optional --verify-app-smoke"| SMOKE["TestClient: /health, reject stale cookie (401),<br/>owner /auth/unlock, /notes & attachment SHA-256 readback"]
```

### 4.1 Non-Destructive Default & Positive Disposable-Target Authorization

Ordinary restoration in Phase 2.7 is strictly **non-destructive**:

- **Operational Target Refusal:** `restore_backup()` unconditionally rejects targets matching `dev_db_cfg` (`db_host`/`db_port`/`db_name`), port `5435` + database `siriusos`, system databases (`postgres`, `template0`, `template1`), non-empty PostgreSQL schemas, non-empty `target_storage_root` directories, active vault paths, the destination `dest.root` / `backup_dir` subtree, or `.local/postgres-*` paths. In-place operational replacement options (`allow_operational_target`, `confirm_target_db`) were disabled in Phase 2.7 (`BackupPreflightError`) and removed from CLI flags.
- **Read-Only Preflight Ordering:** `_preflight_target_cluster_readonly()` validates `server_version_num >= 180000` and `>= backup_pg_major * 10000`, `pg_available_extensions` (`pgcrypto`, `plpgsql`), `pg_control_system()`, target occupancy, and disposable provenance BEFORE creating roles, altering permissions, terminating backends, or issuing any DDL (`CREATE` / `DROP`).
- **Two-Factor Cryptographic Disposable Provenance (`--drop-existing-isolated-db`):** Automated dropping of an existing database is restricted exclusively to test environments (`target_environment == "test"`) AND requires **both** factors to match independently: (1) an in-database marker `_siriusos_recovery.disposable_target_marker` matching the cluster's `pg_control_system()` `system_identifier` and target DB name, and (2) matching SHA-256 `secretHash` against `<dest>/runtime/disposable-recovery-targets.json` created by `provision_disposable_recovery_database()` / `--register-disposable-target`. Unrelated occupied DBs—even with SiriusOS-like names or active sessions—cannot be dropped or terminated. (`pg_dump` always passes `--exclude-schema=_siriusos_recovery`.)

### 4.2 Authentication Recovery Policy

Restoring an un-normalized backup could inadvertently revive historical `owner_sessions` or unconsumed `owner_bootstrap_tokens` that were revoked after the backup was captured. Therefore:

1. **Exact Restore First:** Immediately after `pg_restore` and physical file restoration, `reconcile_restored_database(..., allow_normalized_auth_delta=False)` verifies 100% row-for-row cryptographic equality across all **57** domain/security tables (`rowCount`, `pkSha256`, and deterministic UTC canonical `to_jsonb` `tableSha256`), PL/pgSQL `sirius_*` functions, `trg_*` triggers, indexes, and `FileObject` rows.
2. **Session & Reservation Revocation:** Unless `--no-revoke-sessions` is passed for pure byte-forensic tests, `_normalize_restored_security_state()` revokes every non-revoked session in `owner_sessions`, revokes unconsumed `owner_bootstrap_tokens`, expires stale `active` rows in `storage_upload_reservations`, preserves the owner's Argon2id `password_hash` and `credential_version`, and inserts a `disaster_recovery_session_revocation` row into `security_events`.
3. **Post-Normalization Reconciliation:** `reconcile_restored_database(..., allow_normalized_auth_delta=True)` confirms `53/53` non-auth tables remain bit-for-bit identical, `activeSessions == 0`, `activeBootstrapTokens == 0`, `activeUploadReservations == 0`, and `ownerCount`/`ownerCredentialVersion` match identically before marking the catalog entry `restoreVerified = true`.
4. **Role Privileges:** `_apply_least_privilege_grants()` grants schema ownership/DDL to `siriusos_migrator` and restricts `siriusos_app` strictly to `SELECT, INSERT, UPDATE, DELETE` on tables and `USAGE, SELECT` on sequences (`REVOKE ALL ON SCHEMA public FROM PUBLIC`).

### 4.3 Handling Verification or Restoration Failures

```mermaid
flowchart LR
    ERR["Corruption / Key Mismatch / Interrupted IO / Mismatch"] --> STAGE{"Phase of Failure?"}
    STAGE -->|"During backup capture/verify"| QUAR["Scrub temp dump, mark state='failed',<br/>move stage dir to quarantine/;<br/>prior verified backups untouched"]
    STAGE -->|"Preflight / decrypt / wrong key"| ABORT["Fail closed immediately before touching target DB or vault"]
    STAGE -->|"During pg_restore"| ROLL["--single-transaction rolls back partial DB state;<br/>target remains isolated for investigation"]
    STAGE -->|"During file object restore"| CLEAN["Temp .part unlinked via finally;<br/>incomplete object never promoted to objects/"]
    STAGE -->|"Post-restore reconciliation mismatch"| BLOCK["Raise BackupReconciliationError;<br/>catalog NOT marked restoreVerified"]
```
