# SiriusOS — Authentication API Contracts & Frontend Boundary (Phase 2.2)

> **Scope Notice:** Only authentication, session management, security audit, and health endpoints exist in Phase 2.2. Business workspace APIs (`/api/v1/resources`, `/api/v1/notes`, `/api/v1/tasks`, etc.) remain deferred to Phase 2.3+.

---

## 1. Endpoint Inventory

### Public Endpoints (`public_router`)
| Method & Path | Purpose | Security Controls |
|---|---|---|
| `GET /health`, `GET /api/v1/health` | Minimal PostgreSQL connectivity readiness probe | Returns `200 {"status": "ok"}` or `503 {"status": "degraded"}`; zero DB URLs or credentials exposed |
| `GET /api/v1/auth/csrf` | Obtain CSRF token (pre-auth cookie pair if anonymous; session-bound HMAC if authenticated) | Sets `HttpOnly`, `SameSite=Strict`, `Cache-Control: no-store` |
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
- `401 Unauthorized`: Missing, invalid, expired, idle-timed-out, or revoked session, invalid credentials, or uninitialized owner.
- `403 Forbidden`: Untrusted `Origin`/`Sec-Fetch-Site` or missing/invalid/cross-session `X-CSRF-Token`.
- `413 Payload Too Large`: Request body exceeds `max_auth_request_bytes` (`8192` bytes).
- `422 Unprocessable Content`: Malformed JSON/field validation failure or password policy rejection (Pydantic raw `input` stripped so submitted passwords are never returned).
- `429 Too Many Requests`: Persistent IP or global cooldown triggered (`Retry-After` header set).

All `/api/v1/auth/*` responses include `Cache-Control: no-store`, `Pragma: no-cache`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, and `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` on JSON responses.

---

## 3. Reconciling Frontend Prototype (`Phase 1` -> `Phase 2.3+`)
Currently preserved untouched in `src/`:
- [src/services/mock/authService.ts](../../src/services/mock/authService.ts) (`DEMO_ACCESS_PASSCODE`, `sessionStorage` flag `siriusos.prototype_unlocked`), [src/stores/useAuthStore.ts](../../src/stores/useAuthStore.ts), [src/features/auth/LoginPage.tsx](../../src/features/auth/LoginPage.tsx), [src/components/layout/Sidebar.tsx](../../src/components/layout/Sidebar.tsx) (`Lock Workspace`), and [src/features/settings/SettingsPage.tsx](../../src/features/settings/SettingsPage.tsx) (`Security Preview` tab).

**Future Integration Contract (Deferred Beyond Phase 2.2):**
1. App bootstrap calls `GET /api/v1/auth/me` (`credentials: 'include'`) instead of trusting `sessionStorage`.
2. `LoginPage` removes demo banners/passcode hints, acquires pre-auth token via `GET /api/v1/auth/csrf`, submits password via `POST /api/v1/auth/unlock`, holds the returned `csrf_token` in React/Zustand memory only (never `localStorage`/`sessionStorage`/`IndexedDB`), and surfaces `401`, `429` (`Retry-After`), and session-expired states cleanly.
3. Mutations (`Lock Workspace`, `logout`, `logout-all`, session revocation, password rotation) send `X-CSRF-Token` from memory (re-fetched via `GET /api/v1/auth/csrf` after page reload) and reset client TanStack Query caches on logout or `401`.
4. **Deferred HTML CSP Requirements for Frontend Serving:** When production serves the React bundle directly, static HTML CSP must allow `style-src 'self' 'unsafe-inline'` (KaTeX/Tiptap), `worker-src 'self' blob:` (PDF.js worker if bundled), and WebGL canvas requirements without `unsafe-eval`.
