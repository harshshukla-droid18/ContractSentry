# Vercel + Neon deployment guide — $0/month path

**Target:** personal, non-commercial portfolio/hackathon demonstration. The Vercel Hobby plan is not an eligible plan for commercial/business use. Its current terms also state that Vercel may use content submitted through Hobby services for AI/model training. For this reason, use only synthetic/non-confidential OpenAPI specifications on this $0 Hobby deployment. Do not upload client contracts, production API definitions, credentials or personal data. Read current provider terms and free-tier quotas before deploying.

## Architecture

- Frontend: static HTML/CSS/JS served by FastAPI.
- API: FastAPI Python runtime as a single Vercel Function (`app.py`).
- Persistent data: Neon PostgreSQL Free via SQLAlchemy + psycopg.
- Vercel local filesystem: not used for persistent application data. Hosted mode refuses to start with SQLite.
- Local Windows mode remains FastAPI + SQLite under ignored `data/`.

Vercel Functions are serverless and their local filesystem is not a persistent database. Do not switch the Vercel deployment to SQLite, `/tmp`, or checked-in database files. Reports and account metadata are persisted in PostgreSQL.

## 1. Prepare a personal GitHub repository

1. Create a new personal repository for this project.
2. Push the complete project root, including `app.py`, `backend/`, `frontend/`, `requirements.txt`, `pyproject.toml`, `vercel.json` and docs.
3. Do **not** push `.env`, `data/`, `*.sqlite3`, `.venv/`, recovery codes, real OpenAPI contracts or service credentials. `.gitignore` and `.vercelignore` already exclude the main local secret/data paths.
4. Wait for GitHub Actions to finish. Fix any failing test before deployment.

## 2. Create a Neon Free PostgreSQL project

1. Create a Neon account and choose the Free plan.
2. Create a PostgreSQL project and database.
3. Copy the **pooled** connection string from the Neon dashboard; keep its SSL requirement.
4. Store the connection string privately. Never commit it or include it in screenshots/video.

Neon Free has finite project/compute/storage/network quotas and scale-to-zero behavior. When a quota is reached, compute or writes may be suspended/rejected until the next reset or cleanup. The application does not silently upgrade a provider plan.

## 3. Generate a unique hosted session secret

Run locally in PowerShell or CMD:

```powershell
py -c "import secrets; print(secrets.token_hex(48))"
```

Copy the 96-character output into Vercel as `CONTRACTSENTRY_SESSION_SECRET`. Do not reuse the local `data/session_secret.bin` value and do not publish the output.

This secret signs sessions and derives the encryption key for TOTP secrets. Rotating it invalidates existing sessions and makes already encrypted authenticator secrets unreadable; after rotation, use the offline recovery code to reset access and enroll MFA again.

## 4. Import the GitHub repository into Vercel

1. Create/import a project in Vercel and select the personal GitHub repository.
2. Use the project root as the Root Directory. No separate frontend subdirectory is required.
3. The root `requirements.txt`, `pyproject.toml`, `.python-version` (3.14), `app.py` and `vercel.json` provide Python framework detection, runtime selection, FastAPI entrypoint and function file inclusion.
4. Configure environment variables before starting the first deployment. The first Vercel deployment may be sent to Production automatically, so do not deploy with missing/default credentials.

## 5. Set these environment variables in Vercel

Set them for the Production environment and Preview only when you intend to test protected preview deployments. Use your own values; the examples below are not credentials.

| Variable | Required value |
|---|---|
| `CONTRACTSENTRY_DEPLOYMENT_MODE` | `vercel` |
| `DATABASE_URL` | Neon pooled PostgreSQL URL with SSL enabled |
| `CONTRACTSENTRY_SESSION_SECRET` | Unique output of `secrets.token_hex(48)` |
| `CONTRACTSENTRY_BOOTSTRAP_USERNAME` | Unique username, 3–32 letters/digits/dot/underscore/hyphen |
| `CONTRACTSENTRY_BOOTSTRAP_PASSWORD` | Unique password, 12–128 characters |
| `CONTRACTSENTRY_ALLOWED_HOSTS` | Exact production hostname(s), comma-separated, no scheme/path |

Example hostname: `contractsentry-yourname.vercel.app`. Add a custom domain only after it is assigned to the Vercel project. Vercel's `VERCEL_URL` and `VERCEL_PROJECT_PRODUCTION_URL` are also accepted as exact hostnames at runtime.

**Do not use** `Harsh18` / `Harsh@123` as hosted bootstrap credentials. Hosted mode has no default credentials and refuses to start if required environment variables are missing, the session secret is too short or the database URL is not PostgreSQL.

## 6. Deploy and initialize the account

1. Trigger deployment after environment variables are saved.
2. Open the production hostname and sign in with the bootstrap username/password you configured.
3. Open Settings immediately.
4. Change username/password if you want a different account identifier.
5. Set up TOTP with a free authenticator app and verify the six-digit code.
6. Generate the one-time recovery code and save it offline in a separate secure place.
7. Download a workspace JSON backup after initial setup and store it privately.
8. Check `/api/health` after signing in; expected database should be connected and hosted mode should show PostgreSQL in Settings.

The bootstrap username/password are used only when the database has no owner account. Changing those Vercel variables later does not overwrite the existing account; use the Settings page instead.

## 7. Security checklist before sharing the URL

- [ ] Vercel deployment is for personal, non-commercial use under Hobby terms.
- [ ] Neon project remains within Free quotas; do not enable a paid plan or paid add-on.
- [ ] No secrets or `.env` files are in Git history.
- [ ] Hosted mode shows PostgreSQL, not SQLite.
- [ ] Default local credentials do not work on the hosted deployment.
- [ ] MFA is enabled and a recovery code is safely stored.
- [ ] HTTPS is active; hosted session cookies are Secure and HSTS is enabled.
- [ ] Allowed hosts contains only exact expected hostnames.
- [ ] Only synthetic/non-confidential OpenAPI samples are used on Vercel Hobby; its current terms describe possible use of Hobby content for AI/model training.
- [ ] Workspace backup downloaded and kept private.
- [ ] A real manual login/upload/report/export test has been completed against the deployed site.

## Free-tier cost guard

This guide intentionally does not enable paid add-ons, paid AI APIs, SMS, email services, image/QR services, object storage or paid monitoring. Keep provider plan selectors on Free/Hobby and do not accept an upgrade prompt. Free-tier quotas and plan eligibility can change; verify them in the provider dashboards before use. When limits are exceeded, the app may become unavailable or writes may fail; this guide does not promise uninterrupted free hosting.

## Limitations that remain

- Single owner only; not a multi-user SaaS or organization product.
- No email password reset. Offline high-entropy recovery code is used instead.
- No automated scheduled backup or restore/import workflow.
- No formal penetration test, independent audit or load test has been completed.
- Local API specs are parsed in memory and not retained as original source files; report evidence/values are stored in PostgreSQL and may still be sensitive.
