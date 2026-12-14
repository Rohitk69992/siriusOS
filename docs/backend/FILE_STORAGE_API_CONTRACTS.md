# Attachment HTTP contract

Use the [generated OpenAPI document](openapi.v1.json) and [TypeScript adapter](../../src/services/fileStorage.ts). Paths below are relative to `/api/v1/attachments`. Send the owner cookie on every request. For writes send trusted Origin and the current session's `X-CSRF-Token`. Keep tokens in memory.

| Method and path | Behavior |
|---|---|
| POST `/upload` | One multipart `file`, optional `name`, `collectionId` UUID and `tagIds` as JSON array or comma-separated UUIDs, at most 100. Returns 201 and metadata ETag. |
| GET collection, `/{id}`, `/stats` | Paginated list, single record and library counts |
| GET `/storage` | Logical, physical, reserved and retained usage |
| POST `/storage/verify` | Owner integrity check. Treat details as private. |
| PATCH `/{id}` and `/{id}/reading-progress` | Versioned metadata and progress |
| GET or HEAD `/{id}/content` and `/{id}/download` | Inline PDF on content only. Other responses use attachment disposition. HEAD omits bytes. |
| DELETE `/{id}` | Soft delete. Use the returned version for Trash. |

Supply `If-Match` with the quoted metadata version. PATCH accepts `expectedVersion` where defined. Missing, conflicting header/body, stale header and stale body return 428, 422, 412 and 409 respectively. Restore through POST `/api/v1/trash/attachment/{id}/restore` and purge through DELETE `/api/v1/trash/attachment/{id}` with the Trash version.

Ordinary uploads allow PDF, PNG, JPEG, TXT, Markdown and ZIP. Default file and request limits are 50 and 51 MiB. Upload progress counts multipart bytes. Cancellation cannot undo an already committed request. Retry ambiguous responses with the same `Idempotency-Key` and identical content and fields. A new key permits another logical record.

Errors include 401 locked, 403 origin or CSRF, 404 absent or trashed, 408 timeout, 409 identity conflict, 413 size, 415 media, 422 invalid input, 429 capacity busy, 503 unavailable and 507 space or quota.

```mermaid
flowchart TD
  Request --> Guard{Authenticated and active?}
  Guard -->|No| Deny[401 or 404]
  Guard -->|Yes| V{Validator matches?}
  V -->|Fresh| Cached[304 after availability check]
  V -->|Otherwise| R{GET with applicable Range?}
  R -->|No or If-Range mismatch| All[200 full representation]
  R -->|Single valid range| Part[206 with Content-Range]
  R -->|Malformed or multiple| Bad[416 with total size]
```

Content ETags identify bytes. Use `bytes=0-99`, `bytes=100-` or `bytes=-100`. Each request verifies the SHA-256 digest on the same open file handle before sending content or a validator response. A read slot bounds concurrent verification. Range latency includes reading the full object. The private vault requires exclusive trusted OS writers.
