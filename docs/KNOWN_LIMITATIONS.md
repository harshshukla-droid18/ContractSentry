# Known limitations and release boundary — ContractSentry 1.6.0

ContractSentry 1.6.0 is a single-owner API compatibility review tool. Its local mode and Vercel/Neon deployment path have automated coverage, but it is not certified production software or a complete OpenAPI conformance validator.

## Account/security limitations

- One owner account only. No multiple users, RBAC, invitations, tenant isolation, per-user report ownership or enterprise organization model.
- TOTP MFA is optional and must be enabled by the owner. It uses a manually entered secret compatible with free authenticator apps; no SMS, email or paid MFA provider is used.
- Password recovery is through a one-time offline recovery code. There is no email reset because that would require an email service/provider. Recovery clears MFA so the authenticator must be enrolled again.
- The UI can revoke all sessions through a shared session version; it does not expose a per-device session inventory or per-device revocation.
- No password reset email, login notification email, account deletion workflow, scheduled security report, CAPTCHA or third-party threat-intelligence integration.
- Login throttling is per single owner account and not a globally distributed IP reputation system. A malicious party can intentionally cause a temporary account lockout; the offline recovery code remains the recovery path.
- Security activity is retained to the latest 250 events. No IP addresses, passwords, OTPs or recovery-code values are logged.
- Workspace backup is a manually triggered, password/MFA re-authenticated JSON export. Automatic scheduled backups and backup restore/import are not implemented. Protect exported files; they may contain sensitive contract-derived findings.
- The local initial credential `Harsh18` / `Harsh@123` is only a temporary local convenience for a fresh local data directory. Hosted mode has no default account and requires unique bootstrap values.
- No independent penetration test, external security audit, threat-model review, production incident response test or load test has been completed.

## Hosting limitations

- Hosted mode is implemented for FastAPI on Vercel Functions with PostgreSQL persistence. It was not deployed against a live Vercel project or live Neon database in this build environment. The included subprocess tests verify fail-closed environment guards; actual connection strings, region selection and live function routing remain manual checks.
- Vercel Hobby is personal/non-commercial only. Current terms also permit Vercel to use Hobby-submitted content for model training. Use synthetic, non-confidential OpenAPI documents only on this free deployment route.
- Neon Free has hard compute, storage and network transfer quotas. Exhaustion can suspend compute or cause writes/requests to fail. No plan upgrade or paid add-on is configured by this repository.
- Vercel Functions are stateless and `/tmp` is temporary, instance-local storage. SQLite is explicitly rejected in hosted mode; PostgreSQL is mandatory.
- The runtime uses one FastAPI Function; cold starts and database round-trip latency may affect UX. No live load/latency benchmark is claimed.

## OpenAPI analysis boundary

- Supports a practical subset of OpenAPI 3.0.x and 3.1.x; it is not a full official validator.
- Complex compositions, recursive references, all JSON Schema dialect behavior, parameter serialization edge cases, response range precedence and every callback/webhook interaction may require manual review. Unsupported semantics should remain `Needs Review`.
- External `$ref` URLs are not fetched, avoiding uncontrolled SSRF. Some local references are resolved only where the comparator supports them.
- The engine cannot inspect runtime behavior, actual API traffic, consumer source code, generated clients or business-logic regressions.
- `NO_DETECTED_BREAKING_CHANGES` means only that the supported deterministic rule set found no definite breaking item. It is not a release safety guarantee.

## AI boundary

AI is optional and disabled unless explicitly configured. Without a provider, deterministic explanations remain available. AI is advisory only and cannot change parser facts, finding classifications or severity. A third-party provider may have its own costs and privacy terms; none is required for the $0 core workflow.
