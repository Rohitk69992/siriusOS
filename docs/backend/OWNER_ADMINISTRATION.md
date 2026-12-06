# SiriusOS — Owner & Security Operations Guide (Phase 2.2.1)

## 1. Security Boundary of Administrative CLI
Commands under `python -m app.cli` execute directly using local OS privileges + database `siriusos_app` credentials. **Control of the host OS shell is therefore an explicit administrative trust boundary.** Never pass passwords as CLI arguments, store setup tokens in Git or `.env` files, or share single-use bootstrap tokens over untrusted channels.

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

### Generate a Short-Lived Bootstrap Token for First-Time Web Setup (Recommended)
```powershell
backend\.venv\Scripts\python.exe -m app.cli --target dev generate-setup-token
```
*(Issues a single-use, 15-minute CSPRNG token stored only as its SHA-256 hash in `owner_bootstrap_tokens`. Paste this token into the SiriusOS web setup screen at `http://localhost:5173/login` alongside your chosen >=15-character password and optional display name. Refuses to run once an owner exists or when `bootstrap_setup_enabled` is false.)*

### Start Authentication Backend & Frontend UI Locally
Terminal 1 (FastAPI API):
```powershell
Push-Location backend
.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
Pop-Location
```
Terminal 2 (Vite UI with `/api` same-origin proxy):
```powershell
npm run dev
```

### Initialize the Sole Owner Directly via CLI (Headless Interactive Alternative)
```powershell
backend\.venv\Scripts\python.exe -m app.cli --target dev create-owner --username owner --display-name ""
```
*(Prompts silently via `getpass` for password + confirmation; enforces >=15-char NIST/OWASP policy, invalidates any pending bootstrap setup tokens, and fails if an owner already exists.)*

### Administrative Password Recovery (Preserves All Workspace Data)
```powershell
backend\.venv\Scripts\python.exe -m app.cli --target dev reset-owner-password
```
*(Replaces Argon2id hash, increments `credential_version`, revokes all active `owner_sessions` and pending bootstrap tokens, clears login/setup cooldowns, and logs `admin_password_reset` without deleting workspace records.)*

### Clear Temporary Login & Setup Rate Limits
```powershell
backend\.venv\Scripts\python.exe -m app.cli --target dev clear-rate-limits
```

### Prune Expired Sessions, Stale Attempts & Used Setup Tokens (Preserves Active Sessions)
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
