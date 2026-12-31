> Historical release record. This document describes an earlier 1.5.x build and is superseded by `UPGRADE_1_6_0_AUDIT.md` and the current `BUILD_VERIFICATION.md`.

# Upgrade 1.5 — Requirements and Audit Coverage (packaged as 1.5.1)

## Baseline reviewed

Upgrade 1.5 starts from the supplied/generated `ContractSentry_Demo_Upgrade_1.4` source. It was checked against the ContractSentry Master Project Blueprint and the recorded 1.4 feature/issue list before modifications.

## Fixes implemented

### Comparison engine and parser

- Response status validation now accepts valid `1XX`–`5XX` ranges such as `2XX`; out-of-range codes such as `099`, `600`, `6XX` and `000` are rejected.
- `openapi` version matching is anchored; non-empty `info.title` and string `info.version` are required.
- Operations still require a non-empty `responses` object, with response entries requiring a non-empty description or local `$ref`.
- Path Item `$ref` is rejected with an explicit unsupported-feature error instead of yielding an empty operation map and a false-safe result.
- Path placeholders must have corresponding required path parameters. Parameter refs are resolved for validation.
- Local references are decoded/checked as JSON Pointers; external refs remain blocked.
- YAML parsing has duplicate-key, nesting, node and alias safeguards; JSON duplicate keys are also rejected.
- Comparison now surfaces request/response requiredness relaxation/tightening, nested schema constraint changes, parameter schema and serialization changes, every declared media type, response headers/links, operationId add/remove/change, operation metadata, document-level server/webhook/security changes and OpenAPI dialect changes.
- Complex/unsupported semantics are raised as `Needs Review` instead of silently disappearing where the comparator can observe the changed declaration.
- Schema references are compared even when the `$ref` string is unchanged, so an updated component target is not skipped.
- Ruleset version is now `demo-1.1`.

### Application security and data handling

- The unauthenticated demo is loopback-only: peer IP and Host header are checked; non-loopback requests are rejected.
- Mutating requests with an `Origin` header must match the local request origin; malformed origin values are rejected safely.
- Aggregate request-body cap (5 MB) complements the 2 MB-per-file cap and prevents the app from buffering unlimited multipart data.
- API responses use `Cache-Control: no-store`; security headers include `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` and `Permissions-Policy`.
- SQLite connections are committed/rolled back and closed explicitly.
- Optional AI provider URLs are parsed and validated; plain HTTP is allowed only for exact loopback hosts. Provider redirects are not followed.
- AI explanation generation is only an explicit POST action; the GET endpoint was removed to avoid an unexpected external provider call on a read request.
- Docker/Render public-deployment manifests and instructions were removed. This ZIP only documents local run mode.

### UI and effects

- Regression checklist state is loaded on report open, validated against existing task IDs, and saved per comparison.
- Mobile sidebar closed state uses `inert` + `aria-hidden`; page content becomes inert while the drawer is open; focus enters the drawer, Escape/scrim/outside-click close and focus returns.
- localStorage/sessionStorage reads/writes are wrapped against storage exceptions.
- Scroll reveal has an `IntersectionObserver` fallback.
- Existing effects remain restrained: custom visible scrollbars, horizontal strip snapping, scroll progress, back-to-top, reveal, hover/ripple and reduced-motion handling. No parallax, 3D tilt, magnetic cursor, marquee or hidden-scrollbar behavior was added.

## Blueprint coverage

| Blueprint area | Upgrade 1.5 status |
|---|---|
| Two-file YAML/JSON upload | Implemented in local demo |
| Basic OpenAPI validation and upload safety | Implemented as a documented practical subset; not full conformance |
| Operation additions/removals | Implemented |
| Request parameters and requiredness | Implemented for supported parameter shapes |
| Request/response schema property/type/enum changes | Implemented with conservative review for unsupported semantics |
| Evidence, compatibility, severity, report filters | Implemented |
| Regression checklist | Implemented; browser-local persistence |
| JSON export / browser print | Implemented |
| History | Local SQLite implementation |
| AI explanations | Optional, disabled by default; deterministic fallback |
| Authentication / RBAC / multi-user history | Not implemented; demo is loopback-only |
| GitHub/CI integration and runtime traffic | Future scope; not implemented |
| React/Spring Boot/MySQL blueprint stack | Not implemented in this demo; FastAPI/SQLite stack is disclosed |

## Verification results

The latest local run is documented in `BUILD_VERIFICATION.md`. Automated unit/API/UI-contract tests (56 passed), Python compilation, JavaScript syntax and CSS parsing pass. ZIP integrity is checked separately at packaging time.

## Explicitly not certified

- No production readiness, formal penetration test, full OpenAPI conformance or load-test claim.
- No live browser automation pass: Chromium navigation is blocked by the current execution policy. Windows Edge, actual visual regression and screen-reader testing remain manual verification items.
- Loopback-only is not login/authentication. Do not expose or port-forward this demo.

## 1.5.1 package correction

The previous 1.5 archive bundled the backend package and browser assets under one `app/` folder. That made the expected frontend/backend separation difficult to identify. Version 1.5.1 moves the FastAPI implementation into `backend/app/` and the browser UI into `frontend/static/`, updates runtime/static-asset paths, and adjusts tests and launch scripts. This does not change the implementation language or framework.
