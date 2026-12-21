# SiriusOS — Local Self-Managed PostgreSQL Setup Guide

SiriusOS Phase 2.1 runs dedicated, isolated **PostgreSQL 18.4** clusters bound strictly to loopback (`127.0.0.1`) so existing OS database services (`5432`, `5433`) remain completely untouched.

## 1. Environment & Roles Setup
- Copy [infrastructure/env.example](../../infrastructure/env.example) to `.local/siriusos.env` (already gitignored) or set `SIRIUSOS_*` environment variables with strong unique passwords for:
  - `SIRIUSOS_DB_MIGRATION_PASSWORD` (`siriusos_migrator` on port `5435`)
  - `SIRIUSOS_DB_APP_PASSWORD` (`siriusos_app` on port `5435`)
  - `SIRIUSOS_TEST_DB_MIGRATION_PASSWORD` & `SIRIUSOS_TEST_DB_APP_PASSWORD` (on port `5436`)

## 2. Manage Local PostgreSQL 18.4 Instances (Windows PowerShell)

```powershell
# Initialize and start isolated dev (5435) and test (5436) clusters
powershell -ExecutionPolicy Bypass -File infrastructure\manage_local_pg.ps1 -Action init -Mode dev
powershell -ExecutionPolicy Bypass -File infrastructure\manage_local_pg.ps1 -Action init -Mode test

# Check status / stop / start / restart / interactive psql shell
powershell -ExecutionPolicy Bypass -File infrastructure\manage_local_pg.ps1 -Action status -Mode dev
powershell -ExecutionPolicy Bypass -File infrastructure\manage_local_pg.ps1 -Action psql -Mode dev
powershell -ExecutionPolicy Bypass -File infrastructure\manage_local_pg.ps1 -Action stop -Mode test
powershell -ExecutionPolicy Bypass -File infrastructure\manage_local_pg.ps1 -Action start -Mode dev
powershell -ExecutionPolicy Bypass -File infrastructure\manage_local_pg.ps1 -Action restart -Mode test

# Completely wipe isolated test cluster only (refuses dev)
powershell -ExecutionPolicy Bypass -File infrastructure\manage_local_pg.ps1 -Action destroy-test -Mode test
```

## 3. Portable Docker Compose Alternative (Linux / Containers)
When running in a Docker-enabled environment:
```bash
docker compose -f infrastructure/docker-compose.yml up -d
```

## 4. Python Virtual Environment, Migrations & Admin CLI

```powershell
# Check PostgreSQL health, schema parity, and zero-row emptiness
backend\.venv\Scripts\python.exe -m app.cli.db_admin --target dev health
backend\.venv\Scripts\python.exe -m app.cli.db_admin --target dev --role app inspect-schema
backend\.venv\Scripts\python.exe -m app.cli.db_admin --target dev verify-empty

# Run migrations / drift check
Push-Location backend
.venv\Scripts\alembic.exe -x target=dev upgrade head
.venv\Scripts\alembic.exe -x target=dev check
Pop-Location
```
