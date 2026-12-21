# SiriusOS — Authentication & Security Architecture (Phase 2.2.1)

## 1. Design Summary

SiriusOS implements single-owner password-only authentication using **FastAPI**, **Argon2id (`argon2-cffi`)**, opaque **PostgreSQL-backed sessions (`owner_sessions`)**, HMAC-SHA256 **synchronizer CSRF tokens**, persistent **atomic PostgreSQL rate limiting (`auth_rate_limit_buckets`)**, single-use CLI-issued **bootstrap setup tokens (`owner_bootstrap_tokens`)**, real **React SPA auth wiring (`LoginPage`, `useAuthStore`, `SecuritySettingsSection`)**, and least-privilege DB execution (`siriusos_app` DML-only role).

- **Implemented Scope (Phase 2.2 + Phase 2.2.1):** CLI bootstrap setup tokens, browser-based first-time owner password creation, owner initialization/recovery CLIs, Argon2id verification, cookie/session lifecycle, CSRF/CORS/origin protection, security headers, persistent login & setup rate limiting, audit logging, and real frontend login/setup/Settings security management.
- **Deferred Scope (Phase 2.3+):** General workspace CRUD REST APIs (`/resources`, `/notes`, `/tasks`), IndexedDB-to-PostgreSQL data migration, reverse-proxy TLS termination (Nginx/Caddy/Cloudflare), object storage ACLs, and optional future MFA (TOTP/WebAuthn/Passkeys).
- **Important Security Disclaimers:** Following OWASP and NIST SP 800-63B-4 guidance mitigates common remote attack classes but does **not** claim formal compliance certification. Password-only login is **not phishing-resistant**, and authentication alone cannot protect against a compromised host OS, privileged server administrator, malicious browser extension, or stolen unlocked device.

---

## 2. Architecture Diagrams

### Diagram A — Authentication Architecture

```mermaid
flowchart LR
    Browser["Browser / API Client"] -->|HTTPS / Loopback Cookie + X-CSRF-Token| MW["FastAPI Middleware (TrustedHost, CORS, Body Cap, Security Headers)"]
    MW --> Router["Auth Router (public_router / protected_router)"]
    Router --> Deps["Security Dependencies (Session Validator, Origin & CSRF Guard)"]
    Router --> Service["Auth Service & Rate Limiter"]
    Service --> PW["Argon2id Verifier (64 MiB, t=3, p=1, Thread Semaphore)"]
    Service --> DB["PostgreSQL 18.4 (siriusos_app DML-Only)"]
    CLI["Host Admin CLI (python -m app.cli)"] --> Service
```

### Diagram B — First-Time Bootstrap Owner Setup Sequence

```mermaid
sequenceDiagram
    participant Admin as Owner (Host Shell CLI)
    participant B as Owner Browser
    participant API as FastAPI Auth Router
    participant DB as PostgreSQL

    Admin->>DB: python -m app.cli generate-setup-token
    DB-->>Admin: Store SHA-256(token_hash) + expires_at; print token once
    B->>API: GET /api/v1/auth/status
    API-->>B: initialized=false, setup_available=true (if loopback & enabled)
    B->>API: GET /api/v1/auth/csrf
    API-->>B: Set-Cookie preauth_csrf (HttpOnly) + header token
    B->>API: POST /api/v1/auth/setup (bootstrap_token, display_name?, password, confirm)
    API->>API: Validate Body<=8KiB, Origin, CSRF, is_bootstrap_client_allowed, Setup Rate Limit
    API->>DB: Verify unconsumed/unexpired token_hash & password policy, hash Argon2id outside lock
    API->>DB: pg_advisory_xact_lock -> lock token FOR UPDATE -> mark consumed -> create sole Owner -> revoke sibling tokens
    API-->>B: 200 OK (redirect_to_login=true), clear preauth cookie
```

### Diagram C — Authentication Sequence (Unlock)

```mermaid
sequenceDiagram
    participant C as Client
    participant API as FastAPI Auth Router
    participant RL as auth_rate_limit_buckets
    participant PW as Argon2PasswordService
    participant DB as PostgreSQL (owners / owner_sessions)

    C->>API: GET /api/v1/auth/csrf
    API-->>C: Set-Cookie preauth_csrf (HttpOnly) + preauth header token
    C->>API: POST /api/v1/auth/unlock (JSON password + X-CSRF-Token)
    API->>API: Validate Body Size <= 8 KiB, Origin, Pre-auth CSRF
    API->>RL: Atomic FOR UPDATE slot reservation (ip + global buckets)
    alt Rate limit exceeded
        RL-->>API: locked / threshold reached
        API-->>C: 429 Too Many Requests + Retry-After
    else Slot acquired
        API->>DB: Fetch owner snapshot (read only)
        API->>PW: Verify password outside DB locks (Argon2id threadpool)
        alt Invalid password or uninitialized
            API->>RL: Decrement pending, increment failures, log LoginAttempt + SecurityEvent
            API-->>C: 401 Generic authentication error
        else Verified
            API->>DB: SELECT owners FOR UPDATE, confirm credential_version unchanged
            API->>DB: Insert OwnerSession (SHA-256 token_hash + csrf_nonce), log SecurityEvent
            API->>RL: Reset IP & global failure counters, record LoginAttempt(succeeded=true)
            API-->>C: 200 OK + Set-Cookie session (HttpOnly, SameSite=Strict) + session csrf_token
        end
    end
```

### Diagram C — Session Validation Sequence

```mermaid
sequenceDiagram
    participant C as Client
    participant API as FastAPI Protected Route
    participant DB as PostgreSQL (owner_sessions JOIN owners)

    C->>API: Request with HttpOnly session cookie (+ X-CSRF-Token on mutations)
    API->>API: Compute SHA-256(raw_cookie_token)
    API->>DB: Lookup OwnerSession JOIN Owner by token_hash
    alt Missing / Inactive / Revoked / Expired / Idle / credential_version mismatch
        API->>DB: Record invalid_session_rejected SecurityEvent
        API-->>C: 401 Unauthorized
    else Valid Session
        API->>DB: Conditional bounded UPDATE last_seen_at WHERE revoked_at IS NULL
        API-->>C: 200 Authorized response (Cache-Control: no-store)
    end
```

### Diagram D — Password Change Sequence

```mermaid
sequenceDiagram
    participant C as Authenticated Client
    participant API as POST /api/v1/auth/password
    participant PW as Argon2PasswordService
    participant DB as PostgreSQL

    C->>API: Valid Session Cookie + X-CSRF-Token + current/new/confirm passwords
    API->>API: Validate Origin + Session Synchronizer CSRF Token
    API->>PW: Verify current_password & hash new_password (Argon2id, outside DB lock)
    API->>DB: BEGIN -> SELECT owners FOR UPDATE & check credential_version == captured
    API->>DB: Replace password_hash, credential_version += 1, revoke ALL owner_sessions
    API->>DB: Record password_changed SecurityEvent -> COMMIT
    API-->>C: 200 OK + Clear session cookie (re-authentication required)
```

### Diagram E — Security Trust Boundaries

```mermaid
flowchart TB
    subgraph Internet ["Untrusted Network / Browser Boundary"]
        Client["User Browser"]
        Proxy["Planned Reverse Proxy TLS Terminator (Deferred Phase 2.3+)"]
    end
    subgraph AppHost ["Application Trust Boundary (FastAPI / Uvicorn)"]
        FastAPI["FastAPI App (CORS, TrustedHost, CSRF, Security Headers)"]
        AdminCLI["Restricted OS Admin CLI (app.cli)"]
    end
    subgraph DBBoundary ["Database Trust Boundary (PostgreSQL 18.4 127.0.0.1)"]
        AppRole["siriusos_app (DML-only runtime role)"]
        MigratorRole["siriusos_migrator (Alembic DDL schema owner)"]
    end

    Client -->|TLS planned| Proxy
    Proxy -->|Trusted CIDR XFF only| FastAPI
    FastAPI --> AppRole
    AdminCLI --> AppRole
    MigratorRole -.->|Offline Migrations Only| DBBoundary
```

### Diagram G — Authentication Database ER Diagram

```mermaid
erDiagram
    owners {
        uuid id PK
        text username UK
        text display_name
        text password_hash
        boolean is_singleton UK
        boolean is_active
        integer credential_version
        timestamptz password_updated_at
        timestamptz created_at
        timestamptz updated_at
    }
    owner_bootstrap_tokens {
        uuid id PK
        text token_hash UK
        timestamptz created_at
        timestamptz expires_at
        timestamptz consumed_at
        timestamptz revoked_at
        text issued_by_host
        text consumed_by_ip
    }
    owner_sessions {
        uuid id PK
        uuid owner_id FK
        text token_hash UK
        text csrf_nonce
        integer credential_version
        text user_agent
        text device_summary
        text ip_address
        timestamptz created_at
        timestamptz last_seen_at
        timestamptz expires_at
        timestamptz revoked_at
    }
    login_attempts {
        uuid id PK
        timestamptz attempted_at
        text ip_address
        text user_agent
        boolean succeeded
        text failure_reason
    }
    security_events {
        uuid id PK
        uuid owner_id FK
        text event_type
        text outcome
        text client_ip
        text request_id
        jsonb details
        timestamptz occurred_at
    }
    auth_rate_limit_buckets {
        text bucket_key PK
        text scope
        timestamptz window_started_at
        integer failure_count
        integer pending_attempts
        timestamptz locked_until
        integer total_throttles
        timestamptz updated_at
    }

    owners ||--o{ owner_sessions : owns
    owners o|--o{ security_events : logs_for
```

---

## 3. Password & Hashing Policy Decisions
- **Normalization & Length:** Applies Unicode **NFKC** normalization without stripping meaningful spaces, changing case, or truncating passwords. Minimum length: **`15`** characters (`>= 15` per NIST SP 800-63B-4 password-only guidance); maximum **`128`** characters (`64–256` supported).
- **Offline Blocklist ([password_blocklist.py](../../backend/app/auth/password_blocklist.py)):** Curated local filter rejecting contextual terms (`sirius-demo`, `siriusos`), known high-frequency >=15-character leaked phrases (`correcthorsebatterystaple`, `password123456789`), single-character repetition, and >=12-character sequential runs without sending user passwords over external networks.
- **Argon2id Parameters ([password.py](../../backend/app/auth/password.py)):** Default **`memory_cost = 65536 KiB` (64 MiB)**, **`time_cost = 3`**, **`parallelism = 1`**, `hash_len = 32`, `salt_len = 16` (`Type.ID`), exceeding OWASP's `19 MiB / t=2 / p=1` floor (`env` configuration rejects `< 19456 KiB` or `< 2` iterations). Bounded via `anyio.Semaphore(4)` (`max 256 MiB` concurrent Argon2id peak RAM) and executed in threadpool workers so async I/O stays responsive.

---

## 4. Session & Cookie Defaults
| Parameter | Default | Enforcement Source |
|---|---|---|
| Token generation | `secrets.token_urlsafe(32)` (`256` bits entropy) | [security.py](../../backend/app/core/security.py) |
| Persistence | Lowercase SHA-256 hex digest (`owner_sessions.token_hash`) | [sessions.py](../../backend/app/auth/sessions.py) |
| Idle timeout | `60 minutes` (`last_seen_at` bounded update every <=60s) | [config.py](../../backend/app/core/config.py) |
| Absolute lifetime | `7 days` (`168 hours`, never extended past issuance) | [sessions.py](../../backend/app/auth/sessions.py) |
| Active session limit | `10` concurrent active sessions (oldest evicted cleanly) | [sessions.py](../../backend/app/auth/sessions.py) |
| Production cookie | `__Host-siriusos_session` (`HttpOnly`, `Secure`, `SameSite=Strict`, `Path=/`, no `Domain`) | [router.py](../../backend/app/auth/router.py) |
| Local HTTP cookie | `siriusos_session` (`HttpOnly`, `SameSite=Strict`, `Path=/`; `Secure=False` blocked in `production`) | [config.py](../../backend/app/core/config.py) |
| Credential rotation | Password change & admin reset increment `credential_version` & revoke all sessions | [service.py](../../backend/app/auth/service.py) |

## Browser lock recovery

A pending logout conceals the workspace before the network round trip. Automatic restoration checks browser storage before accepting an existing session. A public session identifier lets the browser retry revocation for the original session after connectivity returns. If the target cannot be identified, the UI requires explicit owner action. The [closure report](PHASE_2_4_FINAL_CLOSURE.md) records browser tests for failed storage reads and writes, reload, cross-tab locking and replacement sessions.
