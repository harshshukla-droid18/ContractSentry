import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _hosted_import(extra_env):
    env = os.environ.copy()
    for key in (
        "DATABASE_URL", "CONTRACTSENTRY_DEPLOYMENT_MODE", "CONTRACTSENTRY_SESSION_SECRET",
        "CONTRACTSENTRY_BOOTSTRAP_USERNAME", "CONTRACTSENTRY_BOOTSTRAP_PASSWORD",
        "CONTRACTSENTRY_ALLOWED_HOSTS", "CONTRACTSENTRY_DATA_DIR", "VERCEL",
    ):
        env.pop(key, None)
    env.update(extra_env)
    env["PYTHONPATH"] = str(ROOT / "backend")
    return subprocess.run(
        [sys.executable, "-c", "import app.main"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
    )


def test_hosted_mode_refuses_to_start_without_required_environment():
    result = _hosted_import({"CONTRACTSENTRY_DEPLOYMENT_MODE": "vercel"})
    assert result.returncode != 0
    assert "Hosted deployment is not configured" in result.stderr
    assert "DATABASE_URL" in result.stderr


def test_hosted_mode_rejects_sqlite_persistence():
    result = _hosted_import({
        "CONTRACTSENTRY_DEPLOYMENT_MODE": "vercel",
        "DATABASE_URL": "sqlite:////tmp/should-not-run.sqlite3",
        "CONTRACTSENTRY_SESSION_SECRET": "s" * 96,
        "CONTRACTSENTRY_BOOTSTRAP_USERNAME": "deployment-owner",
        "CONTRACTSENTRY_BOOTSTRAP_PASSWORD": "Very-Long-Hosted-Password-2027!",
    })
    assert result.returncode != 0
    assert "requires a PostgreSQL DATABASE_URL" in result.stderr


def test_hosted_mode_rejects_short_session_secret_before_database_access():
    result = _hosted_import({
        "CONTRACTSENTRY_DEPLOYMENT_MODE": "vercel",
        "DATABASE_URL": "postgresql://user:pass@127.0.0.1/db?sslmode=require",
        "CONTRACTSENTRY_SESSION_SECRET": "too-short",
        "CONTRACTSENTRY_BOOTSTRAP_USERNAME": "deployment-owner",
        "CONTRACTSENTRY_BOOTSTRAP_PASSWORD": "Very-Long-Hosted-Password-2027!",
    })
    assert result.returncode != 0
    assert "must contain at least 64 characters" in result.stderr
