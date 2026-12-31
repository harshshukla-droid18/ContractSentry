# UI/UX and Account Experience — ContractSentry 1.6.0

- Added a dedicated two-column authentication entry screen with navy/teal visual language, restrained decorative geometry, clear hierarchy and responsive single-column layout.
- Added accessible form labels, password visibility toggle, inline error status, disabled/loading button state and focus styling.
- Added a signed-session-aware bootstrap: the workspace is shown only after the server confirms authentication.
- Added signed-in account identity and sign-out control to the top bar.
- Removed visible “Demo” wording from the application shell; workspace labels now use neutral local-workspace terminology.
- Dashboard retains a fast prepared-analysis action and starts with a saved Users API comparison on the first empty-database launch.
- Preserved light/dark/system themes, reduced-motion handling, responsive navigation, evidence report tabs, keyboard interactions, scroll progress and restrained hover/reveal effects.
- Full screen-reader and cross-browser visual assessment remains pending.

- Expanded Settings with username/password lifecycle, one-time offline recovery code, TOTP authenticator setup/disable, session revocation, security activity, backup and clear-history controls; sensitive actions request password re-authentication and TOTP when enabled.
- Hosted/local sign-in mode is described accurately, with MFA prompt restored after session expiry and no visible prepared-route terminology.
