# Package layout — ContractSentry 1.6.0

```text
ContractSentry_Final_1.6.0/
├── app.py                         # FastAPI entrypoint used by Vercel
├── backend/
│   ├── app/main.py                # Auth, MFA, middleware, DB adapter and APIs
│   ├── app/engine.py              # OpenAPI parser and comparator
│   ├── app/ai.py                  # Optional advisory explanation adapter
│   ├── app/samples/               # Synthetic Users API YAML fixtures
│   ├── requirements.txt           # Backend runtime dependencies
│   └── requirements-dev.txt       # Test dependencies
├── frontend/static/               # Login, dashboard, report, settings and assets
├── tests/                         # API, engine, account, MFA and deploy guard tests
├── .github/workflows/ci.yml       # CI checks on push and pull request
├── .github/dependabot.yml         # Weekly pip and GitHub Actions update checks
├── .env.example                   # Variable names/placeholders only
├── .python-version                # Vercel Python runtime selector
├── vercel.json                    # Function duration and included runtime files
├── run_windows.bat                # Windows local launcher
├── run_unix.sh                    # macOS/Linux local launcher
└── docs/                          # Deployment, security, walkthrough and audit docs
```

Private local data, virtual environments, caches, Python bytecode and real `.env` values are excluded from the ZIP.
