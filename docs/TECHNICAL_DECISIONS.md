# Technical decisions — ContractSentry 1.6.0

## Runtime stack

- Backend: Python 3.11–3.14, FastAPI, SQLAlchemy and psycopg.
- Frontend: static HTML, CSS and vanilla JavaScript.
- Local persistence: SQLite under ignored `data/`.
- Hosted persistence: PostgreSQL via `DATABASE_URL`. Hosted mode rejects SQLite.
- Vercel entrypoint: root `app.py`; `.python-version` selects Python 3.14.

The Master Project Blueprint proposed React + TypeScript + Vite, Java 21 + Spring Boot and MySQL. That alternative stack is not the one implemented in this source release; the current project does not claim parity with it.

## Authentication and account lifecycle

- Single-owner account; not a user/tenant administration system.
- PBKDF2-HMAC-SHA256 password hashes with independent random salts.
- Signed eight-hour session cookie: HttpOnly, SameSite=Strict, Secure in hosted mode. A database session-version integer invalidates all previously issued cookies.
- Optional RFC 6238-style TOTP codes with encrypted secret at rest. The encryption key is derived from the local persistent secret or hosted session secret.
- High-entropy, one-time offline recovery code; only a digest is stored. Password recovery consumes it, revokes sessions and clears MFA.
- Re-authentication uses current password and, when enabled, a valid TOTP code for sensitive actions.
- No email/SMS dependency, external identity provider or paid MFA service.

## Hosted persistence rationale

Vercel Functions are stateless and their `/tmp` storage is temporary and instance-local; SQLite is therefore unsuitable as persistent hosted storage. Hosted mode requires PostgreSQL and strong environment variables. Local mode preserves SQLite to keep the laptop workflow simple.

## Zero-cost dependency policy

No paid service/API is required for the core workflow. Optional AI is disabled unless independently configured; email, SMS, paid object storage, paid monitoring and subscription/billing integrations are intentionally omitted. Free provider limits/terms still apply and can change.

## Security design choices

- Loopback peer/Host validation in local mode; exact allowlisted hosts in hosted mode.
- Validate Origin on state-changing requests when the browser sends it; SameSite=Strict cookies provide an additional CSRF barrier.
- Bound aggregate request size and individual upload size.
- Reject external `$ref` retrieval; parse untrusted specs in memory and do not retain raw files.
- Apply CSP and standard response security headers; HSTS only in hosted HTTPS mode.
- Security activity is capped at 250 rows; never log secrets/OTP/recovery code values.

## Data portability

Workspace backup is a manual JSON export protected by password and optional TOTP re-authentication. Restore/import and scheduled backup are deliberately not included yet; exported reports can still contain sensitive API details.
