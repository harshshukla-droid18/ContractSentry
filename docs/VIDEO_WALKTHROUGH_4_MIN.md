# ContractSentry — Four-Minute Recording Walkthrough

This is a click-by-click presentation plan using the already prepared local workspace. Do one rehearsal before recording. Keep the API terminal open and use the browser at `http://127.0.0.1:8000`.

## Before pressing Record

1. Start the project with `run_windows.bat` and wait until the sign-in page opens.
2. Sign in with the local-only initial username `Harsh18` and password `Harsh@123`. If you have enabled TOTP, enter the current six-digit authenticator code as well.
3. Confirm the dashboard already shows **Prepared Users API comparison**. On a first launch, this entry is generated automatically from the bundled synthetic YAML files.
4. Close unrelated windows and set the browser zoom to 90–100%. Keep the API terminal visible only if you want to prove that the local service is running.

## Timed script

### 0:00–0:25 — Sign-in and product purpose

**On screen:** Sign-in page, then enter the username and password and click **Sign in to workspace**.

**Say:** “ContractSentry is an API compatibility review tool. It compares an existing OpenAPI contract with a proposed version and highlights changes that may affect current API consumers. I’ll show the complete review workflow.”

### 0:25–0:55 — Dashboard and prepared workspace

**On screen:** Point to the comparison metrics and the preloaded **Prepared Users API comparison** in Recent comparisons. Click **Open** on that row.

**Say:** “The workspace starts with a prepared, reproducible API comparison, so the reviewer can inspect the result immediately. The dashboard summarises stored comparisons and the number of findings by compatibility category.”

### 0:55–1:40 — Release gate and detected changes

**On screen:** Show the report Overview and the `BLOCK RELEASE` decision. Click **API Changes**. Briefly point to the removed response property, newly required request property, changed type and added operation. Use a filter once, then reset to **All**.

**Say:** “The engine separates breaking, non-breaking and review-required changes. This report is blocked because it contains definite breaking changes. Additive changes remain visible rather than being hidden.”

### 1:40–2:20 — Evidence and impact

**On screen:** Click **Impact & Evidence**. Open the removed `email` response field and newly required `currency` request field. Point to method, endpoint, old/new values, rule ID and source pointer.

**Say:** “Every finding is backed by contract evidence. For example, removing a response field can affect clients that still read it, while making a request field mandatory can cause older clients to fail validation. The tool shows the exact contract location to review.”

### 2:20–2:45 — Regression test plan

**On screen:** Click **Test Plan**. Tick one checklist item. Refresh the browser, reopen the same report, and show the checked state remains.

**Say:** “The report also suggests targeted regression checks. Checklist progress is saved locally per comparison so it remains available after a refresh.”

### 2:45–3:25 — Upload and run a new comparison

**On screen:** Click **New comparison**. In the baseline picker select `backend/app/samples/users-v1.yaml`; in the candidate picker select `backend/app/samples/users-v2.yaml`. Name it `Users API release review` and click **Run compatibility analysis**.

**Say:** “The same workflow supports user-supplied YAML or JSON specifications. Both files are validated before the deterministic comparison runs. Invalid specifications return a clear error instead of producing a partial report.”

### 3:25–3:50 — Export and history

**On screen:** From the new report click **Export JSON**. Return to the report and click **Print / Save PDF** to show the print dialog (cancel it after showing). Open **Comparison history** and show the newly saved record.

**Say:** “The resulting analysis can be exported as structured JSON or printed to PDF. Completed comparisons remain in local history and can be reopened for review.”

### 3:50–4:00 — Settings and close

**On screen:** Open **Settings**. Show account/password controls, authenticator status, recovery code configuration status, security activity, theme and database type. Do not reveal the actual recovery code or secret. Finish on the dashboard.

**Say:** “Account security includes password management, optional authenticator-based two-factor verification, one-time offline recovery, session revocation and a security activity trail. ContractSentry uses deterministic rules for compatibility decisions; AI explanations remain optional and advisory.”

## Recording rules

- Do not claim that the tool executes the generated regression tests; it creates a suggested checklist only.
- Do not say AI is active unless the provider is actually configured. “Not configured” is an honest status.
- Do not call the analysis a guarantee of runtime compatibility or full OpenAPI conformance.
- Do not show private API contracts, secrets, terminal environment variables, or the `data/` folder.
- Do not show the password, authenticator secret or recovery code in the recording; sign in before the timed narration or crop the credential entry if necessary.
- If the upload picker does not open at the project root, navigate to the extracted project folder and then `backend` → `app` → `samples`.
