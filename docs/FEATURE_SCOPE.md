# ContractSentry 1.6.0 — Feature Scope

## Implemented core workflow

- Sign in to a single-owner workspace.
- Upload baseline and candidate OpenAPI YAML/JSON specifications.
- Parse/validate files within documented size and format constraints.
- Compare supported operations, parameters, request/response schemas, media types and selected metadata changes.
- Classify findings deterministically as Breaking, Non-breaking or Needs Review with separate severity/evidence.
- Review overview, API changes, impact/evidence and suggested regression checklist.
- Export JSON, print/save PDF, search/delete history, and download a re-authenticated workspace backup.
- Preloaded synthetic Users API comparison for first-run usability.

## Implemented account and workspace settings

- Change username and password.
- Optional TOTP two-factor authentication using a free authenticator application.
- One-time offline recovery code; no email or SMS cost.
- Password/MFA re-authentication for sensitive identity, backup, report deletion, history deletion and session revocation actions.
- Revoke all sessions, view recent security activity, choose Light/Dark/System theme and review engine/storage status.

## Deployment support

- Local Windows/macOS/Linux launch path using SQLite.
- Hosted Vercel FastAPI entrypoint and PostgreSQL adapter.
- Hosted startup fails closed when PostgreSQL/secrets/bootstrap credentials are missing or invalid.
- GitHub Actions CI and Dependabot dependency update workflow.

## Explicitly out of scope for this zero-cost single-owner release

Email/SMS reset, paid AI APIs, premium monitoring, multi-user RBAC, teams/tenants, custom roles, per-device session inventory, account invitations, scheduled backup/restore, GitHub PR integration, CI/CD release gate integration, runtime traffic analysis, generated contract tests and full OpenAPI semantic conformance.
