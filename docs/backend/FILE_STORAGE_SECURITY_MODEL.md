# Trust boundaries

All attachment and Trash operations require the owner session. Mutation guards run before multipart parsing. Upload also requires an explicit trusted Origin. Session cookies are HttpOnly. The UI records only the value `1` under `siriusos.logoutPending` while revocation is unresolved. A local lock cannot revoke a disconnected server session. Retry from the login screen.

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
