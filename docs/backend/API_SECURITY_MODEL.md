# SiriusOS — Phase 2.3 API Security Model

## Phase 2.8 integration

The local proxy sets the workspace profile. FastAPI checks the target independently. Review mode rejects workspace mutations. Profile headers never grant identity or replace CSRF. See [authority checks](FULL_STACK_INTEGRATION_ARCHITECTURE.md).

## Phase 2.4 update

The [storage security model](FILE_STORAGE_SECURITY_MODEL.md) covers the multipart exception, owner-only range access and quarantine. File uploads use the guarded streaming route, while ordinary writes retain their JSON contract.

## Earlier design record

## 1. Authentication & Authorization Boundary

- **Default-Deny Architecture:** `api_v1_router` applies `Depends(require_api_owner)` globally across every business-domain router ([router.py](../../backend/app/api/v1/router.py)), enforcing valid opaque `HttpOnly` session cookies (`siriusos_session` in loopback dev, `__Host-siriusos_session` in TLS prod) backed by SHA-256 `token_hash` rows in `owner_sessions`.
- **Verified Public Allowlist (`6` Routes Only):**
  1. `GET /health`
  2. `GET /api/v1/health`
  3. `GET /api/v1/auth/status`
  4. `POST /api/v1/auth/setup` (strictly local loopback/configured CIDR + single-use token + bootstrap flag)
  5. `GET /api/v1/auth/csrf`
  6. `POST /api/v1/auth/unlock`
- **All Other Endpoints (`168` Operations):** Fail closed with `401 Unauthorized` when unauthenticated (verified across every OpenAPI route in [test_auth_api_and_sessions.py](../../backend/tests/test_auth_api_and_sessions.py)).

## 2. CSRF, Origin, CORS & Response Caching

- **Session-Bound CSRF & Origin Validation (`require_api_mutation`):** Every `POST`, `PUT`, `PATCH`, and `DELETE` endpoint under `/api/v1/` validates:
  - Trusted `Origin` / `Referer` against `allowed_origins` and `Sec-Fetch-Site` rejection on `cross-site`.
  - Constant-time HMAC verification of `X-CSRF-Token` against the active owner session nonce (`csrf_nonce`).
- **Strict Media Type Enforcement:** Mutating endpoints with a non-empty body or non-JSON `Content-Type` reject with `415 Unsupported Media Type` (`unsupported_media_type`).
- **CORS Preflight & Header Exposure:** Allows credentials and explicit headers `Content-Type`, `X-CSRF-Token`, `X-Request-ID`, `If-Match`, `Idempotency-Key` across methods `GET, POST, PUT, PATCH, DELETE, OPTIONS`; exposes `ETag`, `X-Request-ID`, `Retry-After`.
- **Caching & Transport Headers:** All `/api/v1/*` HTTP responses set `Cache-Control: no-store`, `Pragma: no-cache`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: no-referrer`.

## 3. Request Size Ceilings (DoS Mitigation)

`main.py` enforces streaming byte limits before full JSON parsing, scoped by endpoint class (`AppSecuritySettings`):
- `/api/v1/auth/*`: **8 KiB** (`max_auth_request_bytes = 8192`) -> `413 Payload Too Large`
- `/api/v1/imports/*`: **10 MiB** (`max_import_request_bytes = 10_485_760`) -> `413 Payload Too Large`
- All other `/api/v1/*` endpoints: **2 MiB** (`max_api_request_bytes = 2_097_152`) -> `413 Payload Too Large`

Bounded pagination defaults to `limit=50` and caps `limit <= 200` across list endpoints, `<= 500` nodes in `/graph`, `<= 93` days in `/calendar/agenda`, `<= 31` catch-up iterations in `/tasks/recurrence-check`, and `<= 200` items/collection in `/workspace/snapshot`.

## 4. Input Hardening, XSS & Injection Protections

- **Mass-Assignment Rejection:** Every request schema inherits `CamelModel` with Pydantic `extra="forbid"`, rejecting unexpected client attributes (`id`, `version`, `deletedAt`, `createdAt`, `updatedAt`, `ownerId`, etc.) with `422 Unprocessable Content`.
- **Rich HTML XSS Sanitization ([html_sanitizer.py](../../backend/app/domains/html_sanitizer.py)):** Mirrors `src/utils/sanitize.ts` server-side across all `Note` creates/updates/revisions and Markdown imports:
  - Strict 34-tag and safe-attribute allowlist; strips `<script>`, `<style>`, `<iframe>`, `<object>`, `<embed>`, `<form>`, `<svg>`, `<math>` along with their inner content.
  - Strips `on*` event attributes and rejects `javascript:`, `vbscript:`, `data:`, `file:`, and `about:` URIs (including whitespace/HTML-entity obfuscated variants).
- **Safe URL Validation ([shared.py](../../backend/app/domains/shared.py)):** Resources, Inbox URLs, and Custom Database `url` cells permit only `http://` and `https://` URLs with valid domains, rejecting `javascript:`, `data:`, and `file:` schemes (`422`).
- **CSV Formula Injection Neutralization:** `/exports/resources?format=csv` prefixes leading `=`, `+`, `-`, `@`, `\t`, and `\r` characters with `'` so exported spreadsheets cannot trigger formula execution.
- **SQL Injection & Least-Privilege Runtime:** All queries use bound SQLAlchemy expressions executed under the `siriusos_app` DML-only PostgreSQL role. Operational logs (`siriusos.api`) emit only `method`, `path`, `status`, `duration_ms`, and `request_id`, never request bodies, cookies, tokens, or passwords.

## Phase 2.3.1 Security Hardening Additions

- **Pre-Body Auth, CSRF & Media-Type Guard (`PreBodyGuardedRoute`):** Applied to `protected_router` and all **18** `/api/v1` sub-router modules (`dependencies.py`, `deps.py`) so authentication (`401`), CSRF + Origin validation (`403`), and JSON `Content-Type` (`415`, including `Transfer-Encoding: chunked`) execute before FastAPI reads or parses request bodies.
- **Incremental Pure-ASGI Streaming Body Guard:** `SecurityHeadersAndBodyLimitMiddleware` (`main.py`) counts streamed chunks incrementally against per-surface caps (`max_auth_request_bytes`, `max_import_request_bytes`, `max_upload_request_bytes` = `50 MiB`, `max_api_request_bytes`) without buffering full payloads in RAM (`413 payload_too_large`), converts `ClientDisconnect` to `400`, and sets `redirect_slashes=False`.
- **JSON Nesting Depth & Argon2id DoS Controls:** `CamelModel` enforces `max_json_nesting_depth` (`32`), `password_change` adds persistent rate limiting (`pw_change:*`, default `5` failures) and Argon2id verification slot concurrency protection (`service.py`), and production startup rejects weak `csrf_secret_key` entropy, `"0.0.0.0"` hosts/origins, `db_echo=True`, and `rolsuper`/`rolbypassrls` runtime roles (`verify_database_role_privileges`).
- **Sanitization Hardening (`html_sanitizer.py`, `sanitize.ts`):** `_skip_stack` tuple tracking safely skips disallowed subtrees (including HTML comments, `<svg>`, `<annotation-xml>`, `<maction>`, `<mglyph>`, `<script>`), preserves `<details open><summary>`, constrained `<img>` tags, and safe MathML tags, blocks protocol-relative `//` links, and strips invisible Unicode formatting characters.
- **Repository Secret Hygiene:** Enforced by [.gitignore](file:///C:/SiriusOS/.gitignore), [.gitleaks.toml](file:///C:/SiriusOS/.gitleaks.toml), and [scripts/verify_repo_security.ps1](file:///C:/SiriusOS/scripts/verify_repo_security.ps1) (see [REPOSITORY_SECURITY.md](file:///C:/SiriusOS/docs/backend/REPOSITORY_SECURITY.md)).
