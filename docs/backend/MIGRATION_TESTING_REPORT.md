# Migration test evidence

The synthetic archive harness exercises a linked note and two logical PDF attachments sharing one object. It uses Chromium, the actual browser database module, Python ZIP inspection and a second browser context. The PostgreSQL test prepares the object twice, verifies its bytes and checks logical and physical counts. Additional fixtures exercise parent ordering, timestamps, unknown fields, cycles, duplicate destination preferences, note history, task children, graph edges, pins and a false checkbox. Archive rejection tests cover corruption, unknown collections, missing mappings and unexpected members. These fixtures cover a subset of the required migration matrix.


## December 13 verification

The full isolated regression passed 89 tests in 441.36 seconds before the final rehearsal router changes. The subsequent focused suite passed 12 tests with one warning, including the test-only authenticated FastAPI router, PostgreSQL restart, a fresh Uvicorn process, and retrieval of the note relationship and both PDF checksums. The HTTP upload used FastAPI TestClient with a real Chromium-produced ZIP. The normal app continues to exclude the rehearsal router. The frontend suite passed 52 tests after fixing a simulated session that expired on the test date. Production build succeeded.

| Case | Unique PDF bytes | ZIP bytes | Export ms | Validation ms | First physical preparation ms | Preview ms | Confirmed execution ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Small | 862 | 6,872 | 12 | 6 | 292 | 343 | 520 |
| Near limit | 50,332,521 | 50,338,551 | 636 | 802 | 709 | 990 | 1,946 |

Each case used two identical two-page synthetic PDFs, one note and one logical transaction. The larger PDF uses a long synthetic text stream. Execution timings include revalidation and reuse of already prepared bytes. Measurements are single local samples. They exclude browser startup. No migration-specific peak RSS or peak temporary disk measurement was captured. Set RUN_MIGRATION_LARGE=1 for the larger case and RUN_STORAGE_BROWSER=1 for the exclusive restart check.

The test exercises refusal after a subsequent saved-view edit and successful removal of the unchanged isolated import after the synthetic edit is undone. Physical bytes remain available. The independent all-domain fixture exercises learning sessions and revision history, goal associations, focus history, calendar links, resource links, activities, preferences, tags, notes, tasks, projects and custom database records. It does not establish full legacy-field coverage.
