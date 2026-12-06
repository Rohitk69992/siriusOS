# SiriusOS — Prototype Storage Architecture (Phase 1)

## 1. Browser Storage Layout

SiriusOS uses two IndexedDB object stores under database `siriusos-db` (`DB_VERSION = 1`), plus minimal non-sensitive UI keys in `localStorage` and `sessionStorage`:

| Mechanism | Key / Store | Contents | Purpose |
|---|---|---|---|
| IndexedDB (`siriusos-db`) | `workspace` -> `snapshot` | `WorkspaceSnapshot` (`schemaVersion: 2`) | Authoritative structured records across all modules |
| IndexedDB (`siriusos-db`) | `workspace` -> `preferences` | `WorkspacePreferences` | Appearance, layout, shortcuts, timezone, reflections |
| IndexedDB (`siriusos-db`) | `workspace` -> `meta` | `{ initialized, demoCleanupVersion, lastCleanupRemovedCount?, lastCleanupAt?, createdAt }` | Tracks schema initialization and one-time legacy demo cleanup |
| IndexedDB (`siriusos-db`) | `blobs` (keyed by `attachment.id`) | `{ id, data: ArrayBuffer, mimeType, sizeBytes, updatedAt }` | Binary file payloads (PDFs, images, docs) |
| `localStorage` | `siriusos.theme` | `'dark' \| 'light' \| 'system'` | FOUC-free theme hydration before React mounts |
| `localStorage` | `siriusos.active_focus_timer` | Timestamped timer state | Preserves active focus clock across refreshes |
| `sessionStorage` | `siriusos.prototype_unlocked` | `'1'` | Simulated route-guard preview state |

## 2. Persistence Guarantees & Limitations

- Records and uploaded files persist across normal page reloads and Vite development-server restarts provided the same browser profile and origin (`http://localhost:5173`) are used.
- Per-file browser upload cap is **50 MB** (`MAX_PROTOTYPE_FILE_BYTES`).
- Changing browser profiles, changing ports/origins, clearing site data, or browser quota eviction will remove stored prototype data.
- Phase 1 browser storage is **not** durable production storage and must not hold the sole copy of irreplaceable personal files.

## 3. Portable ZIP Backup Format (`formatVersion: 1`)

Archives produced by **Storage & Backup → Download Full Backup (.zip)** contain:
- `manifest.json` (`format: "siriusos-backup-zip"`, `formatVersion: 1`, `workspaceSchemaVersion`, `includesBinaryFiles: true`, `recordCounts`, `files[]` with SHA-256 hashes and archive paths)
- `workspace.json` (`WorkspaceSnapshot` with UUIDs and normalized relationships)
- `preferences.json` (`WorkspacePreferences`)
- `files/<attachmentId>-<sanitizedOriginalName>` (raw binary payloads)
