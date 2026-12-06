# SiriusOS — Known Limitations & Deferred Capabilities (Phase 1)

## 1. Phase 1 Prototype Limitations

1. **Simulated Authentication Only:** The login screen (`sirius-demo`) simulates an owner route guard in `sessionStorage` and does not encrypt IndexedDB or protect against local devtools inspection.
2. **Browser-Bound Persistence:** IndexedDB data is bound to the browser profile and origin (`http://localhost:5173`). Storage eviction or clearing site data erases prototype records unless backed up via `.zip`.
3. **No Live Third-Party Scraping:** The Knowledge Vault "Parse URL (Mock)" action infers platform/type/title locally from the URL string (`fetchSimulatedLinkMetadata`). Fetching remote HTML titles/descriptions requires the Phase 2 backend.
4. **Scanned PDFs (No OCR):** PDF.js renders visual pages and extracts existing PDF text layers. Scanned image-only PDFs display an informational notice because OCR is deferred.
5. **Non-Browser File Formats:** Word (`.docx`), PowerPoint (`.pptx`), and Excel (`.xlsx`) uploads store intact binaries in IndexedDB and display accurate metadata plus download actions rather than proprietary in-browser document renderers.
6. **Client-Side Recurrence Evaluation:** Recurring tasks evaluate deterministically when the app starts or refreshes rather than running on a background cron server.
7. **Security Controls Preview:** Password rotation, session revocation, login audit history, and device management in Settings are UI design previews labeled `Backend Pending`.
8. **Weekly review history.** [ReviewPage](../src/features/analytics/ReviewPage.tsx) stores weekly reflections under `YYYY-MM-W`. Saving a later week in the same month replaces the earlier entry. The monthly review uses a separate key. Use dated notes to keep a weekly history.
9. **Recovery.** ZIP restores use multiple writes. Merge can replace preferences, including scratchpad text and review reflections. Read the [recovery guide](PROTOTYPE_STORAGE.md) before restoring.

## 2. Explicitly Deferred to Later Phases

- Real owner authentication (Argon2id password verification + HTTP-only sessions)
- FastAPI backend + self-managed PostgreSQL + server-side object storage
- Cloud hosting, custom domain, HTTPS infrastructure, and multi-device sync
- Browser capture extension and external calendar sync (Google/CalDAV)
- Semantic vector search, RAG, and AI-assisted study recommendations
- OCR and full PDF pen/highlight annotation persistence
- Personal finance, habit tracking, and journal extensions
