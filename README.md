# ContractSentry 1.6.0

ContractSentry compares two OpenAPI specifications and creates an evidence-backed compatibility report. The current runnable application is a **Python + FastAPI backend, SQLAlchemy storage layer, and static HTML/CSS/vanilla JavaScript frontend**. Local mode uses SQLite. Hosted mode requires PostgreSQL. The proposed React + TypeScript + Spring Boot + MySQL architecture in the product blueprint is a separate, not-yet-implemented architecture; this repository does not claim otherwise.

## Windows: run locally

1. Extract the complete ZIP without changing its folder structure.
2. Open the extracted `ContractSentry_Final_1.6.0` folder.
3. Double-click `run_windows.bat`.
4. The launcher creates `.venv`, installs pinned dependencies, starts FastAPI in a separate terminal, waits for readiness and opens the sign-in page.
5. Keep the **ContractSentry API** terminal open while using the app.

Python 3.11 or newer is required. Python 3.14 is supported by this dependency set. First start requires internet access to install packages.

### Initial local credentials

| Field | Local-only initial value |
|---|---|
| Username | `Harsh18` |
| Password | `Harsh@123` |

These are a temporary local presentation credential for a fresh local data folder only. Change the password from **Settings → Password & sign-in** before any network-facing use. The application stores a PBKDF2-HMAC-SHA256 password hash with a unique random salt; the password itself is not stored. Account metadata, SQLite database and local signing/encryption key are placed in the ignored `data/` directory.

The local server binds to `127.0.0.1:8000` and rejects non-loopback peers and unexpected Host headers. Do not expose the local launcher through port forwarding or a reverse proxy.

## Account and security controls

- Change username and password; password is 12–128 characters in normal account lifecycle operations.
- Optional TOTP two-factor authentication, compatible with free authenticator apps. TOTP secret is encrypted at rest using a key derived from the installation/deployment secret.
- One-time offline recovery code; it is displayed once and only its SHA-256 hash is stored. No email, SMS or paid service is required. Password recovery consumes the code, revokes sessions and clears MFA so it can be enrolled again.
- Re-authentication for sensitive changes. When MFA is enabled, username/password changes, recovery-code regeneration, clearing history and session revocation require a current TOTP code as well as the current password.
- Signed eight-hour `HttpOnly`, `SameSite=Strict` session cookie; `Secure` is enabled for hosted HTTPS. Server-side session version allows all sessions to be revoked.
- Account lockout after five failed login attempts in a rolling five-minute window.
- Recent security activity log, workspace JSON backup, delete-history confirmation and theme preference.
- Request/upload limits, local-only mode guard, Host/Origin checks, security response headers, CSP, and remote `$ref` fetching disabled.

Generate a recovery code in Settings and store it away from the computer. Do not store the only copy in the browser or in the same folder as the application. If you enable MFA, keep the recovery code before signing out.

## Prepared comparison and sample data

On a first start with a fresh database, one prepared Users API comparison is created from the bundled synthetic fixtures. Expected result: **5 findings: 3 Breaking and 2 Non-breaking; release gate `BLOCK`**. These are fixture results, not a claim of runtime compatibility or a proof that every OpenAPI semantic is implemented.

- `backend/app/samples/users-v1.yaml` — baseline contract.
- `backend/app/samples/users-v2.yaml` — candidate contract.

See `docs/VIDEO_WALKTHROUGH_4_MIN.md` for the time-coded four-minute recording plan.

## Tests

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements-dev.txt
python -m pytest -q
python -m compileall -q backend/app app.py
node --check frontend/static/app.js
```

The GitHub Actions workflow runs the same automated checks on pushes and pull requests. Dependabot checks Python and GitHub Actions dependencies weekly.

## Deploy to Vercel + Neon at $0/month (personal/non-commercial use only)

This release includes a Vercel FastAPI entrypoint, runtime file inclusion config, PostgreSQL adapter, environment-variable example and deployment guide. See **[`docs/DEPLOYMENT_VERCEL_ZERO_COST.md`](docs/DEPLOYMENT_VERCEL_ZERO_COST.md)** before importing the repository into Vercel.

Important boundaries:

- Vercel Functions are stateless; do not use SQLite or local files as persistent storage on Vercel. Hosted mode refuses to start without PostgreSQL and strong environment secrets.
- Use Neon PostgreSQL Free for the database. Its quotas are limited; the service may suspend compute or reject writes when free allowances are exhausted. Check current limits before launch.
- Vercel Hobby terms limit the plan to personal, non-commercial use. A business/commercial service is not eligible for that plan. Its current terms also state that Hobby content may be used for AI/model training; therefore, use only synthetic/non-confidential API specifications and never upload customer contracts, production definitions, credentials or personal data on this free path.
- Set all environment variables **before the first Vercel deployment**. Never commit `.env`, database credentials, session keys, recovery codes, or real API specifications.
- Set a unique bootstrap password of at least 12 characters. Hosted mode never uses `Harsh18` / `Harsh@123` defaults.
- Enable MFA immediately after first hosted login, generate a recovery code, and download a workspace backup.

## Project structure

```text
ContractSentry_Final_1.6.0/
├── app.py                         # Vercel FastAPI entrypoint
├── backend/app/main.py            # FastAPI, auth, DB adapter and endpoints
├── backend/app/engine.py          # OpenAPI parsing and deterministic comparator
├── backend/app/ai.py              # Optional advisory AI adapter
├── backend/app/samples/           # Synthetic prepared API specs
├── backend/requirements.txt       # Runtime Python dependencies
├── frontend/static/               # Login, dashboard, report and Settings UI
├── tests/                         # Parser, API, auth, MFA and regression tests
├── .github/workflows/ci.yml       # Automated GitHub checks
├── .github/dependabot.yml         # Weekly dependency update checks
├── docs/                          # Deployment, security, test and demo guides
├── .env.example                    # Hosted env variable names only; no secrets
└── vercel.json                     # Vercel Function configuration
```

## Known limitations

- The comparator implements a practical, explicit subset of OpenAPI 3.0.x and 3.1.x, not full conformance or runtime behavior analysis.
- Complex composition, recursive references, all JSON Schema dialect behavior and every parameter serialization edge case can require manual review. Unsupported cases should remain review-level, not be treated as safe.
- This is one owner account, not a multi-user/organization product. No RBAC, invitations, team tenancy, user-owned object model or enterprise audit management is implemented.
- Email-based reset and notifications are deliberately absent to preserve the $0/month constraint. Recovery uses a high-entropy one-time offline code instead.
- The account model is single-owner. Do not share the bootstrap credentials between people; there is no multi-user access isolation or per-user audit ownership.
- No automated backup scheduler or restore/import workflow is included; workspace backup is a manual JSON export. Store it securely and test your own retention procedure.
- The actual Windows Edge/Screen Reader, live Neon PostgreSQL and Vercel deployment flows still require manual verification in the owner's accounts. Passing local automated tests does not certify production readiness.
- AI is optional and off unless configured. Rule-based deterministic explanations remain available without an AI provider.
