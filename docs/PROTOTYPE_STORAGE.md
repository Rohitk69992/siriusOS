# Local storage and recovery

## Finding a workspace

SiriusOS opens the IndexedDB database for the current **browser profile and origin**. Scheme, hostname and port all matter. If a workspace looks empty after restarting Vite, check its printed URL. Return to the original profile and URL before attempting a restore. A different port or profile normally opens separate storage and leaves the original data in place.

Clearing site data, deleting the profile or browser eviction can erase the only local copy. Quota varies by browser and device. **Storage & Backup → Storage Overview** reports an estimate where supported. The upload limit is 50 MiB per file (shown as 50 MB in the UI). A matching size and content hash trigger a duplicate warning in the Library, but both uploads are stored.

## Storage layout

[db.ts](../src/storage/db.ts) opens `siriusos-db` at IndexedDB version **1**. The snapshot schema and ZIP format have their own versions.

| Store or mechanism | Key | Contents |
| --- | --- | --- |
| IndexedDB `workspace` | `snapshot` | Schema **2** records, relationships, attachment metadata and soft-deleted items |
| IndexedDB `workspace` | `preferences` | Appearance, dashboard, pins, shortcuts, time zone, scratchpad and review reflections |
| IndexedDB `workspace` | `meta` | Initialization and legacy cleanup markers |
| IndexedDB `blobs` | Attachment ID | File bytes as an `ArrayBuffer`, MIME type, size and update time |
| `localStorage` | `siriusos.theme` | Theme hint for the first paint |
| `localStorage` | `siriusos.active_focus_timer` | Timer state, including its title and related IDs |
| `sessionStorage` | `siriusos.prototype_unlocked` | Demo route guard flag for the tab |

A new workspace starts empty. [Migrations](../src/storage/migrations.ts) normalize older snapshots on read and during ZIP parsing, filling missing arrays and preference defaults. The [local service](../src/services/mock/mockWorkspaceService.ts) runs [legacy demo cleanup](../src/storage/demoCleanup.ts) once for older workspaces. It identifies records by a demo flag or known seed ID. Ambiguous URL matches are listed for review.

## Choosing an export

| Action | What moves |
| --- | --- |
| Knowledge Vault → CSV, Markdown or Print / PDF | Filtered resources. Print / PDF opens the browser print dialog. |
| Notes → Export Markdown | A single note with basic formatting converted from HTML. Rich blocks may lose formatting. |
| Storage & Backup → Import & Export → Export Metadata-Only JSON | A `snapshot` containing structured data, including note contents. It excludes preferences and uploaded file bytes. |
| Storage & Backup → Backup & Restore (.zip) → Download Full Backup (.zip) | Records, preferences and available file payloads, including files still in Trash. Browser storage keys for the active timer and demo unlock stay local. |

**Import & Export** previews pasted URL lists, CSV and bookmark HTML before adding valid, non-duplicate resources. Selecting Markdown files imports notes immediately. The JSON importer also runs on file selection and looks for a top-level `resources` array. The metadata export nests records under `snapshot`, so it cannot be reimported directly through that control. See the [import handlers](../src/features/storage/StorageAndDataPage.tsx).

## Restoring a ZIP

1. Download a fresh backup of the destination first. Keep the archive private and store irreplaceable originals separately.
2. Under **Backup & Restore (.zip)**, choose **Select .zip Backup File**. Check the preview counts against the source, especially **Binary Files**.
3. Choose a strategy, then select **Confirm & Restore Backup** and **Execute Restore**. **Replace** is the default and overwrites the destination. **Merge** skips existing record IDs, normalized resource URLs and stored file IDs. Incoming preferences take precedence, including scratchpad text and review reflections.
4. Check important notes and open or download a sample of restored files. Merge counts skipped activity entries as well as duplicate items. For a recovery drill, use a fresh browser profile.

[ZIP format v1](../src/storage/backupArchive.ts) contains `manifest.json`, `workspace.json`, `preferences.json` and `files/<attachmentId>-<sanitizedName>`. The exporter skips missing file payloads. The reader checks the format identifier, rejects newer format versions and requires each file listed in the manifest. It can supply default preferences when the preferences entry is absent.

The archive is **unencrypted**. The parser does not recompute content hashes or prove that every attachment has a payload. Restore uses separate writes, and Replace clears the old file store before writing the new files. Only restore trusted archives and keep the original backup until you verify recovery.
