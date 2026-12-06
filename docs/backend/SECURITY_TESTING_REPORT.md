# SiriusOS — Security Testing, Performance & Dependency Audit Report (Phase 2.2)

All database, authentication, concurrency, and headless browser checks executed against real **PostgreSQL 18.4** (`127.0.0.1:5436`, `siriusos_test`) cleanly isolated from `dev` (`127.0.0.1:5435`, `siriusos`).

---

## 1. Execution & Verification Summary

| Suite / Tool | Command & Scope | Result | Exact Metrics |
|---|---|---|---|
| **Backend Pytest Suite** | `backend\.venv\Scripts\python.exe -m pytest tests -v` (`Phase 2.1 + Phase 2.2`) | **PASSED** | **35 passed, 0 failed, 0 skipped** (`77.11s`, `pytest 9.2.0`) |
| **Headless Real Browser Check** | `test_real_chromium_browser_httponly_cookie_storage_and_csrf_boundary` (Microsoft Edge `--headless=new` + live Uvicorn + Postgres) | **PASSED** | Enforced `HttpOnly` (`document.cookie` free of session/preauth tokens), `localStorage.length == 0`, `sessionStorage.length == 0`, CSRF rejection (`403`), cross-origin CORS block, logout clearing (`401`) |
| **Alembic `0002` Lifecycle** | `alembic -x target=test upgrade head -> check -> downgrade 0001 -> upgrade head -> check` & `alembic -x target=dev upgrade head -> check` | **PASSED** | Revision `0002 (head)`, **0 model drift** |
| **PostgreSQL Empty & Privilege Checks** | `python -m app.cli.db_admin --target dev health` & `verify-empty` + `test_app_role_cannot_execute_ddl_privileges` | **PASSED** | `53` domain tables checked, `"is_empty": true` (`0` rows); `siriusos_app` denied DDL |
| **Frontend Regression Suite** | `npm run typecheck; npm test` | **PASSED** | `tsc -b` exit `0`; **11 test files, 40 passed** (`23.00s`) |
| **Python Dependency CVE Audit** | `uvx pip-audit -r backend_reqs.txt` (`pip-audit 2.10.1`) | **PASSED** | **`No known vulnerabilities found`** (earlier dev-only `pytest 8.4.2` finding `PYSEC-2026-1845` resolved by upgrading to `pytest 9.2.0`) |
| **Static Security Analysis** | `uvx bandit -r backend/app -q` (`Bandit 1.9.4`, `4,727` lines scanned) & Python AST scan | **PASSED** | **0 Bandit issues**, **0 unsafe cryptographic primitives** |
| **Repository Secret Scan** | Automated check across `backend/app`, `backend/alembic`, `docs`, `infrastructure`, `src` | **PASSED** | **0 credential leaks** (`$argon2id$` hashes and `.local/siriusos.env` secrets absent) |

---

## 2. Phase 2.2 Test Suite Coverage (`17` New Auth/Security Tests + `18` DB Tests = `35` Total)
- **Owner CLI, Policy & Argon2id (`test_auth_passwords_and_owner_cli.py`, 6 tests):**
  - `test_cli_owner_initialization_and_duplicate_rejection`
  - `test_cli_confirmation_mismatch_rolls_back_cleanly`
  - `test_concurrent_owner_initialization_allows_only_one`
  - `test_password_policy_enforcement_and_unicode_whitespace_rules`
  - `test_argon2id_hashing_verification_upgrade_and_no_leak`
  - `test_admin_reset_preserves_workspace_data_and_records_event`
- **API Endpoints, Cookies, Headers & Sessions (`test_auth_api_and_sessions.py`, 3 broad integration tests):**
  - `test_route_inventory_and_fail_closed_uninitialized` (strict 12-path inventory; fail-closed uninitialized behavior; zero signup/reset/domain APIs)
  - `test_unlock_cookies_headers_validation_and_session_lifecycle` (HTTP `405`/`422` sanitized without Pydantic `input`/`413` body cap; cookie flags; SHA-256 digest persistence; backend restart persistence)
  - `test_session_expiration_limits_revocation_and_password_change` (`max_active_sessions` eviction, individual `DELETE`, idle timeout, capped absolute lifetime, password change & admin reset session invalidation)
- **Rate Limits, Proxy Trust, CSRF, CORS, Logging & Prod Config (`test_auth_rate_limits_csrf_cors_and_logging.py`, 4 tests):**
  - `test_persistent_rate_limiting_spoof_resistance_and_cooldown_recovery`
  - `test_trusted_proxy_xff_resolution`
  - `test_csrf_cors_and_origin_enforcement`
  - `test_security_logging_sanitization_cleanup_and_prod_config_validation`
- **Concurrency Races & Real Headless Browser (`test_auth_concurrency_and_browser.py`, 4 tests):**
  - `test_concurrent_rate_limit_cannot_bypass_threshold` (`8` simultaneous bad logins when `ip_max_failures=3`: `<=3` hit Argon2id/DB attempts, `>=5` return `429`)
  - `test_login_racing_password_change_fails_closed_no_stale_rehash`
  - `test_revoked_session_cannot_be_resurrected_by_last_seen_refresh`
  - `test_real_chromium_browser_httponly_cookie_storage_and_csrf_boundary`

---

## 3. Measured Authentication & Database Performance (`bench_auth.py`, Test Host)
Measured on Windows (`PostgreSQL 18.4` loopback `127.0.0.1:5436`, Argon2id `memory_cost=65536 KiB / 64 MiB`, `time_cost=3`, `parallelism=1`):
- **Argon2id Password Hash (`n=5`):** `min = 153.0 ms`, `avg = 177.1 ms`, `max = 208.2 ms`
- **Argon2id Password Verify (`n=5`):** `min = 153.8 ms`, `avg = 168.9 ms`, `max = 188.9 ms`
- **Persistent Rate-Limit `acquire + release` Roundtrip (`n=5`):** `avg = 10.6 ms`
- **End-to-End `POST /api/v1/auth/unlock` (`n=1`):** `190.6 ms`
- **Authenticated `GET /api/v1/auth/verify` (`n=10`):** `min = 4.2 ms`, `avg = 6.0 ms`, `max = 17.1 ms`

**Limitations & Hardware Notes:**
- Measured under local single-user test concurrency on the workstation (does not substitute for multi-client production load benchmarking under Phase 2.4+ reverse-proxy TLS deployment).
- Semaphore limit `argon2_max_concurrent_verifications = 4` bounds peak Argon2id memory allocation to `256 MiB` (`4 x 64 MiB`).
- Headless Edge Chromium verified same-origin `HttpOnly` cookie semantics over local loopback HTTP (`http://127.0.0.1:<port>`); production `__Host-` `Secure=True` cookie delivery over HTTPS awaits Phase 2.4+ reverse-proxy TLS termination.
