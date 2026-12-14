# SiriusOS — Repository Secret Hygiene & Supply-Chain Security

## Phase 2.8 integration

Keep frozen archives, recheck ZIPs, synthetic browser profiles and all traces outside the checkout. The [integration procedure](LOCAL_FULL_STACK_OPERATIONS.md) uses disposable test data. The security gate covers candidate files and production assets.

## Phase 2.4 update

The current gate requires Gitleaks across all local refs and the public working tree. Synthetic canaries exercise the formerly excluded test path. Only the generic-api-key rule has the two path-and-value exceptions. Skip mode exits 2. See [current audit evidence](FILE_STORAGE_TESTING_REPORT.md).

## Earlier design record

## 1. Public-Repository Security Baseline
`Rohitk69992/siriusOS` must remain safe to audit as a public repository across all tracked files, branches, tags, and commit history. Repository policy and automation rules are defined in [AGENTS.md](file:///C:/SiriusOS/AGENTS.md) and enforced via [scripts/verify_repo_security.ps1](file:///C:/SiriusOS/scripts/verify_repo_security.ps1).

## 2. Exclusions & Container Build Hygiene
- **Root Git exclusions ([.gitignore](file:///C:/SiriusOS/.gitignore)):** Ignores runtime secrets and env files (`.env`, `.env.*`, `*.env`, `*.env.*`, `.pgpass`, `pgpass.conf`, `secrets/`, `credentials/`, `*.secrets.*`) while preserving sanitized templates (`!.env.example`, `!.env.production.example`, `!infrastructure/env.example`); ignores local PG data/dumps (`.local/`, `infrastructure/*.local`, `infrastructure/postgres/data/`, `*pgdata*/`, `*.dump`, `*.bak`, `*.sqlite`, `*.sqlite3`, `*.db`, `*.sql.local`); ignores Phase 2.4+ private runtime paths (`/storage/`, `/uploads/`, `/attachments/`, `/quarantine/`, `/backups/`, `/exports/`, `/tmp_restore/`, and `backend/{storage,uploads,quarantine,backups,exports,tmp_restore}/`); ignores key material (`*.pem`, `*.key`, `*.p12`, `*.pfx`, `*.jks`, `*.keystore`, `*.kdbx`, `id_rsa*`, `id_ed25519*`) and logs/auth state (`logs/`, `backend/logs/`, `*.log`, `playwright/.auth/`, `auth-state.json`, `*storageState*.json`, `.gitleaks-report*`).
- **Docker exclusions ([.dockerignore](file:///C:/SiriusOS/.dockerignore), [backend/.dockerignore](file:///C:/SiriusOS/backend/.dockerignore)):** Excludes `.git/`, `.env*`, `.local/`, `storage/`, `uploads/`, `quarantine/`, `backups/`, `exports/`, `node_modules/`, `.venv/`, `backend/.venv/`, `logs/`, key/certificate extensions, and browser auth artifacts while preserving sanitized `infrastructure/env.example`.
- **Gitleaks policy ([.gitleaks.toml](file:///C:/SiriusOS/.gitleaks.toml)):** Extends default Gitleaks rules, ignores gitignored local runtime/dependency directories during directory scans, and narrowly allowlists only two documented synthetic test strings (`distributed-wrong-guess-2026`, `placeholder-secret-0123456789abcdef012345`) inside `backend/tests/test_auth_rate_limits_csrf_cors_and_logging.py`.

## 3. Repeatable Security Verification Results (Post-Final Code Edit)
1. **[verify_repo_security.ps1](file:///C:/SiriusOS/scripts/verify_repo_security.ps1):** Exited `0`:
   - `git ls-files -ci --exclude-standard`: **0** ignored files tracked in the Git index.
   - Verified all **20** sensitive path classes are ignored by `.gitignore` and all **7** legitimate repository asset paths remain trackable (`infrastructure/env.example`, `docs/backend/physical_schema.sql`, `docs/backend/openapi.v1.json`, `docs/assets/screenshots/home.png`, `backend/alembic/versions/20261206_0001_initial_siriusos_schema.py`, `backend/app/main.py`, `src/app/App.tsx`).
   - Built frontend asset scan (`dist/`): **0** matches for `SIRIUSOS_DB_`, `SIRIUSOS_CSRF_SECRET_KEY`, or `SIRIUSOS_TEST_DB_`.
   - Gitleaks (`--redact`): **11** commits (~3.72 MB) and working-tree directory scan (~6.49 MB) reported **0 leaks**.
2. **`detect-secrets scan` across tracked files (excluding `openapi.v1.json`, `physical_schema.sql`, `package-lock.json`):** Flagged **12** items across **8** files — all inside automated test suites (`test_auth_bootstrap_setup.py`, `test_auth_rate_limits_csrf_cors_and_logging.py`, `test_connection.py`, `test_integrity_and_constraints.py`, `test_persistence_and_empty.py`, `components.test.tsx`, `authFlows.test.tsx`) or the blocked weak-passphrase validator (`src/services/auth/passwordPolicy.ts:27`); **0** findings in `backend/app/`.
3. **Bandit (`uvx bandit -r backend/app -q`):** Scanned **21,439** lines of Python (`0` High, `0` Low, `2` Medium `B104` false-positive matches in `backend/app/core/config.py:319` and `:323` on validation blocklists that explicitly reject `"0.0.0.0"` in production `allowed_origins` and `trusted_hosts`).
4. **`pip-audit` (`backend/.venv`):** Audited **40** third-party packages — **`No known vulnerabilities found`** (exit `0`).
5. **`npm audit --json`:** **2** advisories remain (**0** critical, **0** moderate, **1** high, **1** low):
   - **`pdfjs-dist` (`5.7.284`, affected `>=5.6.83 <6.2.108`, advisory `GHSA-hq66-cqwq-w95j`, high):** Upstream fix requires a major upgrade to `6.2.108`. Mitigated without breaking changes in [PdfViewerModal.tsx](file:///C:/SiriusOS/src/features/library/PdfViewerModal.tsx) (`enableXfa: false`, `useWorkerFetch: false`, `maxImageSize: 16 * 1024 * 1024`, local `ArrayBuffer` buffer loading; `isEvalSupported` was removed in `pdfjs-dist@5.7.284`).
   - **`katex` (`0.16.47`, affected `0.11.0 - 0.18.1`, advisory `GHSA-238p-pmpm-9mq7`, low):** Upstream fix requires a breaking major upgrade (`0.19.1`). Mitigated by strict frontend DOMPurify allowlisting ([sanitize.ts](file:///C:/SiriusOS/src/utils/sanitize.ts)) and backend sanitizer filtering ([html_sanitizer.py](file:///C:/SiriusOS/backend/app/domains/html_sanitizer.py)) stripping `<annotation>`, `<annotation-xml>`, `<maction>`, `<mglyph>`, `<svg>`, `<script>`, and unsafe URIs.

_Scheduled `git`/`env` reminders: always execute `verify_repo_security.ps1` before any manual commit or push; never run pytest against `dev` PostgreSQL (`5435`)._

## Final Phase 2.4 verification

The dated dependency and scanner counts above describe earlier reviews. The [closure report](PHASE_2_4_FINAL_CLOSURE.md) records the later audit. Build the frontend before running the repository gate. The gate checks index blobs, candidate and tracked working files, generated assets and locally reachable history. Exit 0 permits review, 1 reports failure, and 2 reports an incomplete check. Run `python scripts/test_security_gate.py` after scanner changes.

## Phase 2.5 final targeted security update

- **Migration & recovery artifact exclusions**: [`.gitignore`](file:///C:/SiriusOS/.gitignore), [`.dockerignore`](file:///C:/SiriusOS/.dockerignore), and [`backend/.dockerignore`](file:///C:/SiriusOS/backend/.dockerignore) all exclude `siriusos-migration-*.zip`, `siriusos-backup-*.zip`, and `migration-private/` (with `backend/.dockerignore` adding nested `**/siriusos-migration-*.zip`, `**/siriusos-backup-*.zip`, and `**/migration-private/` patterns so backend-context container builds also exclude nested artifacts).
- **Static & Git verification**: Confirmed synthetic canary exclusions across `backend/` Docker context rules (`12` excluded sensitive paths including credentials, private keys, storage/staging, and migration archives/directories; `6` core backend files preserved; `docker` CLI not installed so live `docker build` did not run), confirmed `git check-ignore --no-index` across subdirectories, passed `scripts/test_security_gate.py` (`18` cases), and verified post-build [verify_repo_security.ps1](file:///C:/SiriusOS/scripts/verify_repo_security.ps1) scanning history, Git index blobs, tracked/untracked working tree files, and generated `dist/` artifacts with zero detected leaks.

Performance profiles write generated aggregate JSON under the private OS temporary directory. Keep raw plans, traces and profiles outside Git and container contexts. Publish only reviewed summary metrics. API timing labels use route templates and a constant fallback for unmatched requests.

## Phase 2.7 Backup & Recovery Exclusions

- **Ignored & Context-Excluded Backup Patterns:** [`.gitignore`](../../.gitignore), [`.dockerignore`](../../.dockerignore), and [`backend/.dockerignore`](../../backend/.dockerignore) all exclude encrypted backup payloads (`*.senc`), backup keyfiles (`*.bkey`, `*.backup-key`), managed backup/restore directories (`**/siriusos-backups/`, `**/backup-staging/`, `**/backup-quarantine/`, `**/restore-staging/`, `**/siriusos-restore-*/`), operational state metadata (`**/backup-catalog.json`, `**/backup-attempts.json`, `**/scheduler-state.json`, `**/.siriusos-backup-dest.json`), and isolated test-target provenance ledgers (`**/disposable-recovery-targets.json`).
- **Path, Encryption & Disposable Target Enforcement:** `validate_safe_external_path()` and `generate_key_file()` reject destinations or keys placed inside the SiriusOS repository tree or source vault directories; positive disposable target cleanup pairs `_siriusos_recovery.disposable_target_marker` with `disposable-recovery-targets.json` SHA-256 `proofSecret` verification; [`scripts/verify_repo_security.ps1`](../../scripts/verify_repo_security.ps1) includes explicit Phase 2.7 `$mustIgnore` canaries (`backup-catalog.json`, `backup-attempts.json`, `scheduler-state.json`, `.siriusos-backup-dest.json`, `disposable-recovery-targets.json`) and `$mustAllow` implementation allowances covered by `scripts/test_security_gate.py` (`18` cases).

## Phase 2.8 evidence

Keep readiness output, approval digests, catalog metadata, restore reports, profiles and traces in private storage outside Git. The engineering checkpoint belongs only under ignored .local/engineering/. Never attach raw browser or backend logs. Read-only inventory requires separate authorization for real data. Isolated fixtures use 5436 or disposable recovery clusters. Rebuild the frontend before running the mandatory repository gate. New untracked source files must be included in the working-tree scan.

Final Phase 2.8 continuation verification confirmed: `npm audit --json` (`0` vulnerabilities across `389` dependencies), `pip-audit` (`0` known vulnerabilities across audited PyPI packages; local editables `siriusos-backend` `0.2.0` and `siriusos-database` `0.1.0` skipped), `uvx bandit -q -r backend/app -f json` (`19` findings: `0` High, `3` Medium, `16` Low — `18` prior justified findings plus `1` new `B404` `from subprocess import SubprocessError` import in `backend/app/cli/readiness.py:7`), `python scripts/test_security_gate.py` (`exit 0`), and `scripts/verify_repo_security.ps1` after the final frontend build and documentation updates.
