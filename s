warning: in the working copy of '.dockerignore', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of '.gitignore', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'backend/.dockerignore', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'backend/app/api/v1/attachments.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'backend/app/auth/router.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'backend/app/cli/__main__.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'backend/app/models/__init__.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'backend/app/models/library.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'backend/tests/test_openapi_ts_compatibility.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'backend/tests/test_schema_and_migrations.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'infrastructure/env.example', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'package-lock.json', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'package.json', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'scripts/verify_repo_security.ps1', LF will be replaced by CRLF the next time Git touches it
 .dockerignore                                   |  14 [32m+[m
 .gitignore                                      |  14 [32m+[m
 .gitleaks.toml                                  |  17 [32m+[m[31m-[m
 backend/.dockerignore                           |   8 [32m+[m
 backend/app/api/v1/attachments.py               | 388 [32m++++++++++[m[31m-[m
 backend/app/api/v1/lifecycle.py                 |  34 [32m+[m[31m-[m
 backend/app/auth/dependencies.py                |  55 [32m+[m[31m-[m
 backend/app/auth/password.py                    |   4 [32m+[m[31m-[m
 backend/app/auth/router.py                      |  14 [32m+[m[31m-[m
 backend/app/auth/service.py                     |  29 [32m+[m[31m-[m
 backend/app/cli/__main__.py                     |  12 [32m+[m[31m-[m
 backend/app/core/config.py                      |  57 [32m+[m[31m-[m
 backend/app/domains/library_service.py          | 145 [32m+++[m[31m-[m
 backend/app/domains/lifecycle_service.py        |  66 [32m+[m[31m-[m
 backend/app/main.py                             |  26 [32m+[m[31m-[m
 backend/app/models/__init__.py                  |  10 [32m+[m[31m-[m
 backend/app/models/library.py                   |  86 [32m++[m[31m-[m
 backend/app/schemas/notes_library.py            |  58 [32m+[m[31m-[m
 backend/app/schemas/workspace_lifecycle.py      |   1 [32m+[m
 backend/pyproject.toml                          |   6 [32m+[m[31m-[m
 backend/tests/conftest.py                       |   5 [32m+[m
 backend/tests/test_api_knowledge_and_library.py | 172 [32m++++[m[31m-[m
 backend/tests/test_openapi_ts_compatibility.py  |   3 [32m+[m
 backend/tests/test_phase231_hardening.py        |   6 [32m+[m[31m-[m
 backend/tests/test_schema_and_migrations.py     |   6 [32m+[m[31m-[m
 docs/backend/openapi.v1.json                    | 840 [32m+++++++++++++++++++++++[m[31m-[m
 docs/backend/physical_schema.sql                |  67 [32m+[m[31m-[m
 infrastructure/env.example                      |  23 [32m+[m
 package-lock.json                               | 112 [32m++[m[31m--[m
 package.json                                    |   4 [32m+[m[31m-[m
 scripts/verify_repo_security.ps1                |  78 [32m++[m[31m-[m
 src/features/auth/__tests__/authFlows.test.tsx  |   5 [32m+[m[31m-[m
 src/features/library/PdfViewerModal.tsx         | 103 [32m++[m[31m-[m
 src/features/notes/NoteEditor.tsx               |   2 [32m+[m[31m-[m
 src/stores/useAuthStore.ts                      |  55 [32m+[m[31m-[m
 tests/e2e/siriusos.spec.ts                      |  51 [32m+[m[31m-[m
 vite.config.ts                                  |   2 [32m+[m[31m-[m
 37 files changed, 2307 insertions(+), 271 deletions(-)
