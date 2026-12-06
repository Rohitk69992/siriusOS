# SiriusOS — Owner & Security Operations Guide (Phase 2.2)

## 1. Security Boundary of Administrative CLI
Commands under `python -m app.cli` execute directly using local OS privileges + database `siriusos_app` credentials and use hidden terminal input (`getpass`). **Control of the host OS shell is therefore an explicit administrative trust boundary.** Never pass passwords as CLI arguments or commit `.env` files.

---

## 2. Operational Commands

### Ensure Local PostgreSQL Dev Instance Is Running & Migrated
```powershell
powershell -ExecutionPolicy Bypass -File infrastructure\manage_local_pg.ps1 -Action start -Mode dev
Push-Location backend
.venv\Scripts\alembic.exe -x target=dev upgrade head
.venv\Scripts\alembic.exe -x target=dev check
Pop-Location
```

### Initialize the Sole Owner Account (Interactive Hidden Input)
```powershell
backend\.venv\Scripts\python.exe -m app.cli --target dev create-owner --username owner --display-name "Owner"
```
*(Prompts silently for password + confirmation; enforces >=15-char NIST/OWASP policy and fails if an owner already exists.)*

### Start Authentication Backend Server
```powershell
Push-Location backend
.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
Pop-Location
```

### Administrative Password Recovery (Preserves All Workspace Data)
```powershell
backend\.venv\Scripts\python.exe -m app.cli --target dev reset-owner-password
```
*(Replaces Argon2id hash, increments `credential_version`, revokes all active `owner_sessions`, clears login cooldowns, and logs `admin_password_reset` without deleting workspace records.)*

### Clear Temporary Login Rate Limits
```powershell
backend\.venv\Scripts\python.exe -m app.cli --target dev clear-rate-limits
```

### Prune Expired Sessions & Stale Attempts (Preserves Active Sessions)
```powershell
backend\.venv\Scripts\python.exe -m app.cli --target dev cleanup-security-data
# Optional pruning of security_events strictly older than retention window (default 180 days):
backend\.venv\Scripts\python.exe -m app.cli --target dev cleanup-security-data --include-security-events
```

### Safely Stop Local Services
```powershell
powershell -ExecutionPolicy Bypass -File infrastructure\manage_local_pg.ps1 -Action stop -Mode dev
powershell -ExecutionPolicy Bypass -File infrastructure\manage_local_pg.ps1 -Action stop -Mode test
```
