> Historical release record. This document describes an earlier 1.5.x build and is superseded by `UPGRADE_1_6_0_AUDIT.md` and the current `BUILD_VERIFICATION.md`.

# ContractSentry 1.5.2 — Upgrade Audit

## Requested changes implemented

- Added a branded, responsive sign-in screen with username/password inputs, show/hide password control, inline error state and session information.
- Added single-user server-side authentication with the temporary requested credentials: `Harsh18` / `Harsh@123`.
- Protected application API routes; anonymous users can access only the login shell, static login assets and authentication endpoints.
- Added signed eight-hour `HttpOnly` / `SameSite=Strict` session cookies, PBKDF2-HMAC-SHA256 password verification, per-install random salt/signing key, five-failure temporary login throttling and logout.
- Kept loopback-only peer/Host controls, state-changing Origin validation, upload/request size limits and security headers.
- Removed visible “Demo” labels from the actual dashboard/login UI; workspace and release labels are used instead. Internal API route name is retained for compatibility, but it is not displayed in the interface.
- On a fresh first run with an empty database, adds a prepared Users API comparison to local history. A marker prevents re-seeding if a user later empties history.
- Added a four-minute click-by-click recording guide.
- Updated the Windows launcher to detect an already-used port, start the API in a separate terminal, wait for the homepage to respond, and only then open the browser.
- Updated README, feature scope, deployment boundary, technical decisions, known limitations and verification record.

## Credentials and override

Default local presentation login:

- Username: `Harsh18`
- Password: `Harsh@123`

Set `CONTRACTSENTRY_USERNAME` and `CONTRACTSENTRY_PASSWORD` environment variables before starting the server to override the temporary defaults. Password-derived and signing materials are generated under `data/`; they are excluded from the source ZIP.

## Verification

- 64 automated tests passed.
- Python compilation passed.
- JavaScript syntax validation passed.
- CSS parse passed with no stylesheet parse errors.
- Isolated first-run API smoke passed, including anonymous denial, successful login, seeded comparison, JSON export and logout revocation.
- ZIP packaging/extraction/integrity checked separately.

## Remaining limitations

- Single user only; no account lifecycle, recovery, MFA, roles, record ownership or multi-tenancy.
- Shared default password is temporary and must never be used for public deployment.
- Full Windows Edge visual, screen-reader and manual mobile verification remain pending.
- The comparison engine is not a complete OpenAPI validator and cannot prove runtime compatibility.
- The runnable stack remains FastAPI/Python/SQLite/static HTML-CSS-JavaScript, not React/Spring Boot/MySQL from the Master Blueprint.
