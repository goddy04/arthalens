# Security & Privacy Architecture

> **Beginner Note:** Security is NOT a layer you bolt on at the end—it is built into the walls of the house from day one. Even though you will initially run this app on your own Windows PC, we are building **production-grade security controls** right now so that (a) your personal financial data stays deeply protected locally, and (b) when you eventually deploy to the cloud, your app is already hardened against real-world web attacks.

---

## 1. Non-Negotiable Financial Security Invariants

These five rules are enforced at the architecture, database, and UI levels and may **never** be violated:

1. **Zero Brokerage/Banking Credentials:** ArthaLens will **never** ask for, accept, log, or store brokerage passwords, Demat PINs, UPI PINs, OTPs, CVVs, or netbanking credentials.
2. **Zero Automated Trade Execution:** No buy/sell/redeem order endpoints exist in the platform. Every change to real holdings happens on the user's own regulated broker/AMC platform and is explicitly recorded or imported by the user.
3. **In-Memory-Only Decryption for Future CAS PDFs:** When CAS PDF upload is added in a later phase, the user's PDF unlock password is used strictly in RAM during parsing and immediately discarded—never written to disk, logs, or PostgreSQL.
4. **Zero Secrets in Frontend or Git:** API keys (Gemini, Groq, Tavily), JWT signing secrets, encryption keys, and database URLs live strictly in backend `.env` files (listed in `.gitignore`), never in `NEXT_PUBLIC_*` variables or committed code.
5. **PII Scrubbing Before Cloud AI:** No personal identifiers (name, email, phone, PAN, folio numbers) are ever transmitted to free cloud LLM APIs.

---

## 2. Authentication & Session Security

```mermaid
sequenceDiagram
    actor User
    participant Next as Next.js Frontend
    participant API as FastAPI Backend
    participant DB as PostgreSQL

    User->>Next: Enters email & password
    Next->>API: POST /api/v1/auth/login (HTTPS)
    API->>DB: Fetch user by normalized email
    API->>API: Verify Argon2id hash (constant-time)
    API->>DB: Insert SHA-256 hash of Refresh Token + token_family_id
    API-->>Next: Set HttpOnly Cookies (access_token 15m, refresh_token 7d) + csrf_token
    Note over Next: JS cannot read HttpOnly cookies (protects against XSS theft!)

    Next->>API: POST /api/v1/portfolios/... (Cookies + X-CSRF-Token header)
    API->>API: Verify JWT signature + expiry + CSRF double-submit match
    API->>DB: Query strictly scoped to WHERE user_id = current_user.id
    API-->>Next: 200 OK (User's data only)
```

### Detailed Controls
- **Password Hashing:** **Argon2id** (via `pwdlib[argon2]`), the current OWASP gold standard resistant to GPU brute-force attacks. Enforces minimum 12-character passwords with breach/common-password checks.
- **Token Architecture:**
  - **Access Token (JWT, HS256/EdDSA):** Short **15-minute** lifespan stored in an `HttpOnly`, `SameSite=Lax`, `Secure` (on HTTPS) cookie. Never stored in `localStorage`.
  - **Refresh Token (Opaque 256-bit random token):** **7-day** lifespan, stored in `user_sessions` **only as a SHA-256 hash** (so even a database leak cannot forge active sessions).
  - **Refresh Token Rotation & Reuse Detection:** Every `/auth/refresh` issues a brand-new refresh token and invalidates the old one. If a stolen old refresh token is replayed, the entire `token_family_id` is immediately revoked and logged in `audit_logs`.
- **CSRF Protection:** Because cookies are automatically sent by browsers, every state-changing request (`POST`, `PUT`, `PATCH`, `DELETE`) validates both the `Origin`/`Referer` header AND a double-submit `X-CSRF-Token` header.
- **Role-Based Access Control (RBAC):** Two roles initially (`user`, `admin`). Every protected route passes through FastAPI dependency injection (`get_current_user`, `require_role("admin")`), and every repository method **requires `user_id` as an explicit parameter** to prevent IDOR (Insecure Direct Object Reference) bugs.

---

## 3. Input Validation, Injection & Web Attack Defenses

| Threat (OWASP Top 10) | Plain-English Meaning | Our Concrete Defense |
| :--- | :--- | :--- |
| **SQL Injection** | Attacker types malicious SQL into a search bar to dump/delete tables. | 100% parameterized queries via **SQLAlchemy 2.0 ORM**. Zero raw string-concatenated SQL anywhere in the codebase. |
| **Cross-Site Scripting (XSS)** | Attacker injects malicious JavaScript into notes or AI output to hijack sessions. | React auto-escapes rendered text; Markdown AI responses rendered with strict HTML sanitization (no raw `dangerouslySetInnerHTML`); **Content-Security-Policy (CSP)** headers; `HttpOnly` cookies keep tokens unreachable from JS. |
| **Broken Access Control (IDOR)** | User A changes a URL UUID to view User B's portfolio. | UUID v4 IDs + mandatory `WHERE user_id = current_user.id` check in every query + automated security integration tests proving User A gets `404`/`403` on User B's resources. |
| **Brute-Force & Abuse** | Automated scripts guess passwords or exhaust free AI quotas. | Per-IP and per-user rate limiting (`slowapi`): Login/Register `5/min`, Password Change `3/min`, AI Chat `20/hr`, General API `120/min`. |
| **Malicious File Uploads** | Corrupted Excel/PDF/CSV crashes parser or exploits zip-bombs/XXE. | Strict file extension & magic-byte validation, max file size cap (10 MB), `defusedxml` / safe `openpyxl` (`read_only=True`), and formula-injection neutralization when exporting CSVs. |
| **SSRF (Web Research Engine)** | Tricking the backend's web fetcher into scanning private localhost/cloud metadata IPs (`127.0.0.1`, `169.254.169.254`). | Strict outbound URL validator in `research` module blocking private IPv4/IPv6 CIDR ranges, non-HTTP(S) schemes, and redirect loops! |
| **HTTP Security Headers** | Browser-level hardening against clickjacking and MIME sniffing. | Middleware sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Strict-Transport-Security` (in HTTPS), and strict CORS allowlist (never `*` with credentials). |

---

## 4. Encryption, Secret Management & Backups

- **Encryption in Transit:**
  - Local development runs on loopback `127.0.0.1` only (not exposed to public Wi-Fi).
  - Cloud deployment enforces **TLS 1.3 / HTTPS** end-to-end across Vercel/Cloudflare, Render, and Neon PostgreSQL (`sslmode=require`).
- **Encryption at Rest:**
  - Neon PostgreSQL encrypts volumes at rest automatically.
  - Sensitive user configuration fields (such as an optional personal API key entered in Settings) are encrypted at the application layer using **AES-256-GCM** (`cryptography` library) with a separate `APP_ENCRYPTION_KEY` environment variable before storage.
- **Secret Management Rules:**
  - `.env` is strictly in `.gitignore`; `.env.example` contains placeholder names only.
  - Backend startup validates that `JWT_SECRET_KEY` and `APP_ENCRYPTION_KEY` are at least 32 cryptographically random bytes and refuses to boot in production mode with weak defaults.
  - Pre-commit secret-scanning check recommended before pushing to GitHub.
- **Database Backup Strategy:**
  - Local automated backup script (`scripts/backup_db.ps1`) runs `pg_dump --format=custom` into a timestamped backup folder outside the Git repo (with optional password encryption via 7-Zip/OpenSSL), keeping the last 14 daily backups.
  - Cloud Neon free tier additionally provides built-in point-in-time branch snapshots (24h retention on free tier), supplemented by periodic local encrypted exports.

---

## 5. Audit Logging & Monitoring

- Every sensitive action writes an append-only row to `audit_logs`:
  - `AUTH_LOGIN_SUCCESS`, `AUTH_LOGIN_FAILED`, `AUTH_TOKEN_REUSE_DETECTED`, `AUTH_PASSWORD_CHANGED`
  - `PROFILE_UPDATED`, `TRANSACTION_CREATED`, `TRANSACTION_DELETED`, `IMPORT_BATCH_COMMITTED`
  - `AI_PRIVACY_MODE_CHANGED`, `DATA_EXPORTED`
- **Log Hygiene Rule:** Structured backend logs (`structlog`) run through a redaction processor that strips `Authorization`, `Cookie`, `password`, `api_key`, and `token` fields so secrets can never accidentally leak into terminal logs or log files.
