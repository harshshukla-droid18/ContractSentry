# Run and deployment guide — ContractSentry 1.6.0

## Local Windows mode

1. Extract the complete project root.
2. Double-click `run_windows.bat`.
3. Keep the separate API terminal open.
4. Open `http://127.0.0.1:8000` and sign in with the temporary local credential shown in the root README.
5. Change the initial password, set up TOTP, and generate/store the recovery code.

The local launcher binds to `127.0.0.1` and uses SQLite in the ignored `data/` directory. It rejects remote peers and unexpected Host headers. Do not port-forward or reverse-proxy the local app.

## Hosted mode

Hosted mode is a separate deployment configuration. It requires PostgreSQL and strong bootstrap/session secrets, refuses SQLite, enables HTTPS-only session cookies and HSTS, enforces exact allowed hosts, and disables interactive API docs. Follow `DEPLOYMENT_VERCEL_ZERO_COST.md` for the Vercel + Neon personal/non-commercial path.

## Do not treat free-tier hosting as a production SLA

Vercel Hobby is personal/non-commercial only and its terms currently describe possible AI/model training use of Hobby content. Use synthetic specifications only. Neon Free has hard quotas; compute may suspend and writes may fail when quota/storage limits are reached. This project has not been independently penetrated, load tested, or reviewed for confidential enterprise use.
