# SiriusOS — Authentication API Contracts & Frontend Integration (Phase 2.2.1)

> **Scope Notice:** Only authentication, bootstrap owner setup, session management, security audit, and health endpoints exist in Phase 2.2.1. Business workspace APIs (`/api/v1/resources`, `/api/v1/notes`, `/api/v1/tasks`, etc.) remain deferred to Phase 2.3+.

---

## 1. Endpoint Inventory (`14` Endpoints Total)

### Public Endpoints (`public_router`)
| Method & Path | Purpose | Security Controls |
|---|---|---|
| `GET /health`, `GET /api/v1/health` | Minimal PostgreSQL connectivity readiness probe | Returns `200 {"status": "ok"}` or `503 {"status": "degraded"}`; zero DB URLs or credentials exposed |
| `GET /api/v1/auth/status` | Report initialization state (`initialized`), bootstrap eligibility (`setup_available`), authenticated session state, and server `password_policy` bounds | Queries `owners` count and active `HttpOnly` session cookie; permits `setup_available=true` ONLY when `0` owners exist AND server config + client IP (`bootstrap_allowed_cidrs`) authorize local setup; clears stale dead cookies |
| `GET /api/v1/auth/csrf` | Obtain CSRF token (pre-auth cookie pair if anonymous; session-bound HMAC if authenticated) | Sets `HttpOnly`, `SameSite=Strict`, `Cache-Control: no-store` |
| `POST /api/v1/auth/setup` | Complete first-time single-owner password initialization from an authorized local session | Pre-auth double-submit CSRF + Origin check + `application/json` + 8 KiB body cap + `is_bootstrap_client_allowed(client_ip)` check (`403`) + persistent setup rate limit (`429`) + single-use SHA-256 bootstrap token verification (`401`) + >=15-char NIST/OWASP policy check (`422`) + atomic `pg_advisory_xact_lock` transaction creating sole owner, consuming token, and revoking sibling tokens; clears preauth cookie and returns `{initialized: true, setup_available: false, redirect_to_login: true}` |
| `POST /api/v1/auth/unlock` | Verify owner password via Argon2id and establish PostgreSQL session | Pre-auth double-submit CSRF + Origin check + `application/json` + 8 KiB body cap + persistent IP/global rate limiting + Argon2id verification; rotates CSRF state and issues `HttpOnly` cookie |

### Protected Endpoints (`protected_router`, enforces `require_authenticated_owner` on all routes)
| Method & Path | CSRF Required | Purpose & Response |
|---|---|---|
| `GET /api/v1/auth/me` | N/A (`GET`) | Return minimal authenticated owner summary (`id`, `username`, `display_name`, `password_updated_at`), `current_session_id`, timestamps |
| `GET /api/v1/auth/verify` | N/A (`GET`) | Minimal authorization boundary check returning `{authorized: true, owner_id, session_id, credential_version}` |
| `GET /api/v1/auth/sessions` | N/A (`GET`) | List active non-expired, non-revoked sessions with descriptive `device_summary`, `ip_address`, `is_current` (never exposes `token_hash` or `csrf_nonce`) |
| `POST /api/v1/auth/logout` | Yes (`X-CSRF-Token`) | Revoke current session and clear session cookie |
| `POST /api/v1/auth/logout-all` | Yes (`X-CSRF-Token`) | Revoke all active owner sessions and clear session cookie |
| `DELETE /api/v1/auth/sessions/{session_id}` | Yes (`X-CSRF-Token`) | Revoke specified active session (`404` if unknown/already revoked); clears cookie if revoking current session |
| `POST /api/v1/auth/password` | Yes (`X-CSRF-Token`) | Verify current password, enforce >=15-char policy, update Argon2id hash, bump `credential_version`, revoke ALL active sessions, clear cookie (`reauthentication_required: true`) |
| `GET /api/v1/auth/security-events` | N/A (`GET`) | Paginated (`limit <= 100`, `offset >= 0`) sanitized `security_events` audit stream |

---

## 2. Standard HTTP Status Codes & Response Headers
- `200 OK`: Request succeeded.
- `401 Unauthorized`: Missing, invalid, expired, idle-timed-out, or revoked session, invalid/expired/used bootstrap setup token, invalid credentials, or uninitialized owner.
- `403 Forbidden`: Untrusted `Origin`/`Sec-Fetch-Site`, missing/invalid/cross-session `X-CSRF-Token`, or bootstrap setup denied by environment/network restriction (`setup_forbidden`).
- `409 Conflict`: Setup attempted after an owner identity already exists (`owner_already_exists`).
- `413 Payload Too Large`: Request body exceeds `max_auth_request_bytes` (`8192` bytes).
- `422 Unprocessable Content`: Malformed JSON/field validation failure or password policy rejection (Pydantic raw `input` stripped so submitted passwords/tokens are never echoed).
- `429 Too Many Requests`: Persistent IP or global cooldown triggered (`Retry-After` header set).

All `/api/v1/auth/*` responses include `Cache-Control: no-store`, `Pragma: no-cache`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, and `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` on JSON responses.

---

## 3. Frontend Integration Contract (Implemented in Phase 2.2.1)
- **Same-Origin Dev Proxy ([vite.config.ts](../../vite.config.ts)):** Proxies `/api` to `http://127.0.0.1:8000` with `changeOrigin: false`, preserving `Host` and `Origin` so `SameSite=Strict` `HttpOnly` cookies work identically in development and production.
- **Fail-Closed Auth Client & State ([authApi.ts](../../src/services/auth/authApi.ts), [useAuthStore.ts](../../src/stores/useAuthStore.ts), [Router.tsx](../../src/app/Router.tsx)):**
  - App boot awaits `GET /api/v1/auth/status` before rendering protected routes or `/login`.
  - Session credentials stay strictly in `HttpOnly` browser cookies; CSRF tokens remain strictly in Zustand JS memory (`csrfToken`, never persisted in `localStorage`, `sessionStorage`, or `IndexedDB`) and refresh cleanly via `GET /api/v1/auth/csrf` after page reload.
  - Backend/PostgreSQL unavailability renders an explicit error & retry screen; fake `sirius-demo` fallback logic has been completely removed from runtime routes, login UI, and compiled builds.
- **First-Time Setup & Unlock UI ([LoginPage.tsx](../../src/features/auth/LoginPage.tsx)):**
  - Renders **First-Time Owner Setup** when `!initialized && setupAvailable` (optional display name, single-use CLI bootstrap token with show/hide toggle, create/confirm passwords with show/hide toggles, live strength meter & policy guidance).
  - Clears setup form inputs immediately upon completion and transitions cleanly to **Owner Access** password login.
- **Settings Security Console ([SecuritySettingsSection.tsx](../../src/features/settings/SecuritySettingsSection.tsx), [SettingsPage.tsx](../../src/features/settings/SettingsPage.tsx)):**
  - Replaces Phase 1 disabled previews with real owner password rotation (`POST /api/v1/auth/password`), live active session inspection & revocation (`GET /api/v1/auth/sessions`, `DELETE /api/v1/auth/sessions/{id}`, `POST /api/v1/auth/logout-all`), and security audit log viewing (`GET /api/v1/auth/security-events`).
  - Workspace entities remain in browser IndexedDB for Phase 2.3 API migration; static HTML reverse-proxy CSP requirements (`style-src 'self' 'unsafe-inline'` for KaTeX/Tiptap, `worker-src 'self' blob:` for PDF.js, WebGL canvas without `unsafe-eval`) remain scheduled for Phase 2.4+ reverse-proxy deployment.
