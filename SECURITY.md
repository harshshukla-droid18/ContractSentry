# Security policy

## Supported release

The current repository release is ContractSentry 1.6.0. The application is a single-owner OpenAPI analysis tool; it is not a multi-tenant SaaS product.

## Reporting a vulnerability

Do not post exploit details, secrets, session cookies, recovery codes, real API specifications or personal data in a public issue. Use GitHub's private vulnerability reporting / Security Advisories feature for this repository when enabled. Include the affected version, impact, and a minimal reproducible description. Do not attach production credentials or private contract files.

## Security controls implemented

Password hashing (PBKDF2-HMAC-SHA256 with per-account random salt), signed and revocable sessions, optional TOTP MFA with encrypted secret storage, one-time offline recovery codes, login lockout, re-authentication for sensitive actions, restricted local mode, hosted PostgreSQL requirement, Host/Origin checks, request/file limits, CSP/security headers and audit-event retention are implemented.

## Security limitations

No independent penetration test, formal threat-model review, external security audit, production incident response exercise or load test has been performed. The product is single-owner; it has no RBAC, user invitations, per-user comparison ownership, team tenancy, automated backups or restore/import workflow. Do not treat automated unit/API tests as a security certification.

## Secret handling

Never commit `.env`, `data/`, SQLite files, database URLs, hosted session secrets, authenticator secrets, recovery codes or confidential OpenAPI contracts. Rotate a compromised session secret immediately; existing sessions become invalid and TOTP must be re-enrolled if its encryption key was derived from the old secret.
