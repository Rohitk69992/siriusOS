# Trust boundaries

All attachment and Trash operations require the owner session. Mutation guards run before multipart parsing. Upload also requires an explicit trusted Origin. Session cookies are HttpOnly. The UI records a lock flag and the public identifier of the session awaiting revocation. A SameSite lock cookie provides a second copy. Neither identifier authenticates a request. Automatic restoration requires working browser storage. An explicit password unlock is available when persistence is unavailable. A local lock cannot revoke a disconnected server session. Retry from the login screen.

Keep the vault outside Git, web roots, sync folders and container build contexts. Use a dedicated OS account and owner-only ACLs. Verify Windows inheritance manually. Startup rejects unsafe path components, links and reparse points. Protect the parent directories from local writers. Path checks cannot defeat an administrator swapping directories. Staging and objects must share a filesystem that supports hard links. Use disk encryption for protection at rest. The application does not encrypt each object.

| Default control | Value |
|---|---|
| File / entire request | 50 / 51 MiB |
| Concurrent uploads / reads | 2 / 16 |
| Physical quota / free reserve | 10 GiB / 256 MiB |
| Staging / quarantine | 256 / 128 MiB |
| Stream timeout / reservation lifetime | 120 / 300 seconds |
| Stale parts / quarantine retention | 24 / 168 hours |

The parser enforces limits on actual bytes and fields. Validation checks the extension, claimed MIME, structure and content. PDF checks reject encrypted files and selected active content. Images undergo decoding with a pixel bound. Text requires valid UTF-8. Failed structural checks can enter restricted quarantine. Retention requires maintenance. No public static route serves this tree.

PDF.js uses a bundled worker, bounded image size and disabled XFA and worker fetching. The viewer renders canvas and text, with no document script host. KaTeX trust is disabled. These measures cannot certify arbitrary files as safe. There is no antivirus, OCR or extraction service. Do not publish maintenance detail, cookies, filenames or browser traces. Logout cannot recall downloaded copies.

## Windows host inspection

Run `./scripts/inspect_storage_host.ps1 -StorageRoot $vault` with the intended private vault path. It counts broad allow entries and checks for reparse points across storage areas and the process temporary directory. Inspect individual effective rights locally with `icacls $vault`. Restrict access to the intended service identity and trusted administrators before storing owner documents. Validate volume protection from an elevated shell with `manage-bde -status C:` (substitute the vault volume). Host Defender status describes the machine. SiriusOS does not issue a per-upload antivirus verdict or encrypt individual objects.

For a future Linux deployment, give the service account ownership of its private vault, restrict directories to mode 0700 and private files to 0600, and inspect parent traversal permissions. Use an encrypted volume such as LUKS when the threat includes offline disk access. Configure TLS for network traffic. Protect backups with separate encryption and recovery controls when that phase is approved. Volume encryption protects a powered-off disk. An authorized process on an unlocked host can still read documents.

A local scanning service would require maintained signatures, isolation, bounded execution and a defined failure policy. The current restricted-format pipeline rejects unsupported or structurally unsafe uploads and isolates quarantined bytes. Treat accepted files as unscanned.
