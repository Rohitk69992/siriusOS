# SiriusOS — Database Security Foundation (Phase 2.1)

Phase 2.1 establishes defense-in-depth PostgreSQL security controls without implementing Phase 2.2 login/session HTTP endpoints yet.

## 1. Network & Transport Isolation
- Local PostgreSQL 18.4 dev (`5435`) and test (`5436`) instances bind exclusively to loopback (`listen_addresses = '127.0.0.1'`) configured by [manage_local_pg.ps1](../../infrastructure/manage_local_pg.ps1).
- `pg_hba.conf` permits only loopback IPv4 (`127.0.0.1/32`) and IPv6 (`::1/128`) connections using `scram-sha-256` password authentication (`trust`, `password`, and wildcard remote hosts are disabled).

## 2. Least-Privilege Role Separation
- **Public Schema Lockdown:** `REVOKE ALL ON DATABASE ... FROM PUBLIC` and `REVOKE ALL ON SCHEMA public FROM PUBLIC` prevent ambient access.
- **`siriusos_migrator` (`NOSUPERUSER NOCREATEDB NOCREATEROLE`):** Owns the application database schema and executes Alembic DDL migrations exclusively.
- **`siriusos_app` (`NOSUPERUSER NOCREATEDB NOCREATEROLE`):** Future runtime backend role granted only `USAGE` on `public`, `SELECT, INSERT, UPDATE, DELETE` on tables, and `USAGE, SELECT` on sequences via `ALTER DEFAULT PRIVILEGES`. Verified by automated pytest privilege tests to lack DDL rights (`CREATE TABLE` / `DROP TABLE` raise `InsufficientPrivilege`).
- **Bootstrap Superuser (`sirius_bootstrap`):** Used transiently only during cluster provisioning (`initdb`) with an ephemeral CSPRNG password immediately scrubbed from disk (`Remove-Item .pwfile-*.tmp`).

## 3. Credential Hygiene & Secret Masking
- No credentials are hardcoded in Python source, `alembic.ini`, shell scripts, or Git-tracked config files.
- Runtime credentials load via Pydantic Settings (`SIRIUSOS_*` environment variables or gitignored `.local/siriusos.env` / `.env`).
- [infrastructure/env.example](../../infrastructure/env.example) documents safe template variable names only.
- `ResolvedDbTarget.safe_summary()` and `verify_database_health()` mask credentials (`***` and regex URL credential redaction) before printing diagnostics or errors.

## 4. Single-Owner Identity & Audit Foundation
- `owners` enforces single-owner cardinality via `is_singleton BOOLEAN NOT NULL DEFAULT true CHECK (is_singleton = true) UNIQUE`.
- Zero owner rows, default credentials, or recovery tokens exist in the migrated schema until the Phase 2.2 owner setup flow creates the sole owner record using Argon2id password hashing.
- `owner_sessions`, `login_attempts`, and `security_events` tables are schema-ready for future session revocation tracking, rate-limit forensics, and security audit logging.
