# Build Verification — ContractSentry 1.6.0

**Verification date:** 31 December 2026
**Local verification runtime:** Python 3.13.5, pytest 9.0.2, Node.js 22.16.0
**Scope:** Local account lifecycle, authentication/session controls, TOTP MFA, offline recovery, re-authentication for sensitive actions, comparison workflow, parser regressions, hosted-mode fail-closed configuration, frontend assets and packaging.

## Automated checks — passed

| Check | Result |
|---|---|
| `python -m pytest -vv` | **83 passed** |
| `python -m compileall -q app.py backend` | Passed |
| `node --check frontend/static/app.js` | Passed |
| CSS parser (`tinycss2`) | 0 parse errors in both CSS files |
| `vercel.json` / `pyproject.toml` parsing | Passed |
| Hosted deployment guard subprocess tests | Passed: missing config, SQLite and short session secret refused |
| Legacy `/api/demo/run` route | HTTP 404; prepared comparison uses `/api/comparisons/prepared` |
| Local prepared comparison | 5 findings: 3 Breaking, 2 Non-breaking; release gate `BLOCK` |
| Fresh ZIP extraction | **83 passed** after extracting the release archive into a clean folder |

The suite covers parser and compatibility-rule fixtures, file upload, report retrieval/export/history, prepared comparison, authentication and signed cookies, anonymous API denial, credential rejection and lockout, logout/session invalidation, username/password changes, one-time recovery, TOTP enrollment/login/disable, MFA re-authentication, backup and destructive-action authorization, hosted-mode configuration guards, frontend markup and UI state contracts.

## Security implementation

- Passwords use PBKDF2-HMAC-SHA256 with 600,000 iterations and a unique random 24-byte salt.
- Signed eight-hour `HttpOnly`, `SameSite=Strict` session cookie; `Secure` is enabled in hosted HTTPS mode. Server-side session version invalidates all previous sessions.
- Optional RFC 6238-style TOTP uses a randomly generated secret encrypted at rest with a key derived from the hosted/local signing secret. No SMS, email, QR-hosting or paid MFA provider is required.
- A high-entropy, one-time offline recovery code is stored only as a SHA-256 hash. Consuming it resets the password, clears MFA and revokes prior sessions; MFA must be enrolled again.
- Sensitive account changes, recovery-code regeneration, session revocation, report deletion, history clearing and backup export require password re-authentication and TOTP when MFA is enabled.
- Sign-in lockout, body/upload limits, local loopback guard, hosted Host allowlist, Origin validation, CSP/security headers and disabled remote `$ref` fetching are covered by the current implementation/tests.

## Hosted architecture

- Root `app.py` is the Vercel FastAPI entrypoint; `vercel.json` includes static frontend and bundled synthetic samples.
- Hosted mode refuses to start without PostgreSQL, explicit bootstrap username/password and a 64-character minimum session secret. SQLite is local-only.
- SQLAlchemy uses a small pooled connection configuration for the Neon pooled connection string.
- GitHub Actions is configured to test Python 3.13 and 3.14; the local verification in this environment ran on Python 3.13.5. The Python 3.14 CI job has not yet run in the owner's GitHub repository.

## Environment warning

`python -m pip check` in the shared build environment reports a pre-existing global package conflict: MoviePy 2.2.1 requires Pillow `<12`, while the shared environment contains Pillow 12.3.0. Neither MoviePy nor Pillow is a ContractSentry runtime dependency. This warning is not represented as a clean global-environment dependency check; the project's pinned runtime requirements are separate.

## Manual checks still required

- Run `run_windows.bat` on the owner's Windows machine and confirm the actual Edge visual/responsive flow, keyboard navigation and screen-reader accessibility.
- Configure personal Vercel and Neon accounts, then perform a live deploy and verify login, MFA, upload, comparison, report, export, backup and persistence after a cold start.
- Verify free-tier quotas, terms and privacy settings in provider dashboards before making the URL public. Use only synthetic/non-confidential specifications on the Vercel Hobby path.
- No independent penetration test, formal external security review, fuzz campaign, load test, database restore drill or production SLA verification has been completed.

## Scope boundary

This is a **single-owner** application, not a multi-user/organization product. It does not implement RBAC, invitations, tenant isolation, per-device session inventory, email reset, scheduled backups or backup restore/import. The comparator supports a documented practical subset of OpenAPI 3.0.x/3.1.x, not full OpenAPI conformance or runtime behavior analysis. Automated tests are not a security certification.
