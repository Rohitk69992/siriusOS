# SiriusOS — Error Contracts & HTTP Status Semantics

## 1. Unified Error Envelope (RFC 9457 Compatible)

All `4xx` and `5xx` responses returned by [exceptions.py](../../backend/app/core/exceptions.py) serialize into `application/problem+json` (or clean redacted JSON preserving backward compatibility for auth error keys) with `Cache-Control: no-store` and `X-Request-ID`:

```json
{
  "type": "urn:siriusos:error:domain_conflict",
  "title": "Conflict",
  "status": 409,
  "detail": "Duplicate URL detected: already saved as \"FastAPI Docs\".",
  "code": "domain_conflict",
  "error": "Duplicate URL detected: already saved as \"FastAPI Docs\".",
  "request_id": "a7f3298e12b84a8ca9a0d174cf408f62"
}
```

Validation errors (`422`) additionally supply sanitized per-field diagnostics in `errors[]` (`field`, `message`, `type`), explicitly stripping client-supplied secret `input` values. Internal unhandled errors (`500`) redact tracebacks, SQL queries, DSNs, and host details unconditionally.

## 2. Canonical Status Code & Error Code Registry

| HTTP Status | Exception Class | Canonical `code` Values | When Returned |
|---|---|---|---|
| `400 Bad Request` | `AppSecurityError` / bad client syntax | `security_error` | Malformed JSON or structurally invalid request. |
| `401 Unauthorized` | `AuthenticationFailedError`, `SessionInvalidError`, `BootstrapTokenInvalidError` | `authentication_failed`, `session_invalid`, `bootstrap_token_invalid` | Missing, expired, or revoked session cookie; invalid login password or bootstrap token. |
| `403 Forbidden` | `CsrfValidationError`, `OriginRejectedError`, `SetupForbiddenError` | `csrf_validation_failed`, `origin_rejected`, `setup_forbidden` | Missing/mismatched `X-CSRF-Token`, untrusted `Origin`, cross-site `Sec-Fetch-Site`, or unauthorized network on `/auth/setup`. |
| `404 Not Found` | `EntityNotFoundError`, `SessionNotFoundError` | `entity_not_found`, `session_not_found` | Target UUID does not exist, does not match parent container, or is currently soft-deleted (`deleted_at IS NOT NULL`) outside `/trash`. |
| `409 Conflict` | `DomainConflictError`, `VersionConflictError` (`expectedVersion`), `OwnerAlreadyExistsError` | `domain_conflict`, `version_conflict`, `restore_url_conflict`, `not_in_trash`, `attachment_binary_cleanup_deferred` | Normalized URL duplicate on Resource create/restore/convert; `Idempotency-Key` reused with a different payload; `expectedVersion` body mismatch; strict schema property conversion with incompatible cells; permanent delete outside Trash or on deferred attachments. |
| `412 Precondition Failed` | `VersionConflictError` (`via_if_match=True`) | `version_conflict` | `If-Match` ETag header (`"N"`) does not match current persisted entity `version` (includes current `ETag` response header and `currentVersion`). |
| `413 Content Too Large` | `PayloadTooLargeError` | `payload_too_large` | Body bytes exceed `8 KiB` (`/auth`), `10 MiB` (`/imports`), or `2 MiB` (all other API routes). |
| `415 Unsupported Media Type` | `UnsupportedMediaTypeError` | `unsupported_media_type` | State-changing request with non-empty body or `Content-Type != application/json`. |
| `422 Unprocessable Content` | `RequestValidationError`, `DomainValidationError`, `PasswordPolicyError` | `request_validation_error`, `domain_validation_error`, `password_policy_violation` | Invalid enum/UUID/date/time, mass-assignment extra field, blocked URL scheme, hierarchy/DAG cycle, invalid custom DB cell type/option, mismatched track/topic, invalid timezone. |
| `429 Too Many Requests` | `RateLimitExceededError` | `rate_limit_exceeded` | Auth unlock/setup rate-limit threshold exceeded (returns `Retry-After` header). |
| `501 Not Implemented` | `DeferredFeatureError` | `feature_deferred`, `backup_export_deferred`, `backup_restore_deferred`, `indexeddb_migration_deferred` | Explicit non-stubbed boundary for deferred Phase 2.4 binaries, Phase 2.5 migration, and Phase 2.7 ZIP backups. |
| `503 Service Unavailable` | `OwnerUninitializedError` | `owner_uninitialized` | Operation requiring owner setup when owner row is not initialized. |
