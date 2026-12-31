from pathlib import Path
import hashlib
import sys

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.main import app, _password_record, get_connection  # noqa: E402


def _restore_default_account():
    salt, digest = _password_record("Harsh@123")
    with get_connection() as conn:
        conn.execute("""UPDATE account SET username=?, password_salt=?, password_hash=?,
            recovery_code_hash=NULL, recovery_code_created_at=NULL, failed_attempts=0, locked_until=NULL,
            last_failed_at=NULL, mfa_secret_encrypted=NULL, mfa_pending_secret_encrypted=NULL,
            mfa_enabled_at=NULL, session_version=1 WHERE id=?""", ("Harsh18", salt, digest, 1))


def _signed_client(ip="127.0.0.21"):
    test_client = TestClient(app, client=(ip, 43210), base_url="http://127.0.0.1")
    response = test_client.post("/api/auth/login", json={"username": "Harsh18", "password": "Harsh@123"})
    assert response.status_code == 200, response.text
    return test_client


def test_change_password_updates_hash_and_invalidates_other_sessions():
    signed = _signed_client()
    other = TestClient(app, client=("127.0.0.22", 43210), base_url="http://127.0.0.1")
    other.cookies.set("contractsentry_session", signed.cookies.get("contractsentry_session"))
    try:
        changed = signed.post("/api/settings/password", json={"current_password": "Harsh@123", "new_password": "Better-Long-Password-2026"})
        assert changed.status_code == 200, changed.text
        assert signed.get("/api/settings").status_code == 200
        assert other.get("/api/dashboard").status_code == 401
        relogin = TestClient(app, client=("127.0.0.23", 43210), base_url="http://127.0.0.1")
        assert relogin.post("/api/auth/login", json={"username": "Harsh18", "password": "Better-Long-Password-2026"}).status_code == 200
    finally:
        _restore_default_account()


def test_change_username_updates_identity_and_revokes_old_session():
    signed = _signed_client("127.0.0.24")
    old = TestClient(app, client=("127.0.0.25", 43210), base_url="http://127.0.0.1")
    old.cookies.set("contractsentry_session", signed.cookies.get("contractsentry_session"))
    try:
        result = signed.post("/api/settings/username", json={"current_password": "Harsh@123", "new_username": "Harsh_One"})
        assert result.status_code == 200, result.text
        assert signed.get("/api/settings").json()["account"]["username"] == "Harsh_One"
        assert old.get("/api/dashboard").status_code == 401
    finally:
        _restore_default_account()


def test_one_time_recovery_code_resets_password_and_cannot_be_reused():
    signed = _signed_client("127.0.0.26")
    recovered = TestClient(app, client=("127.0.0.27", 43210), base_url="http://127.0.0.1")
    try:
        generated = signed.post("/api/settings/recovery-code", json={"current_password": "Harsh@123"})
        assert generated.status_code == 200
        code = generated.json()["recovery_code"]
        response = recovered.post("/api/auth/recovery-reset", json={
            "username": "Harsh18", "recovery_code": code, "new_password": "Recovery-Password-2026!"
        })
        assert response.status_code == 200, response.text
        assert recovered.get("/api/settings").status_code == 200
        second = TestClient(app, client=("127.0.0.28", 43210), base_url="http://127.0.0.1")
        reuse = second.post("/api/auth/recovery-reset", json={
            "username": "Harsh18", "recovery_code": code, "new_password": "Another-Recovery-2026!"
        })
        assert reuse.status_code == 400
        login = TestClient(app, client=("127.0.0.29", 43210), base_url="http://127.0.0.1")
        assert login.post("/api/auth/login", json={"username": "Harsh18", "password": "Recovery-Password-2026!"}).status_code == 200
    finally:
        _restore_default_account()


def test_recovery_code_is_not_returned_by_settings_or_backup():
    signed = _signed_client("127.0.0.30")
    try:
        generated = signed.post("/api/settings/recovery-code", json={"current_password": "Harsh@123"})
        code = generated.json()["recovery_code"].replace("-", "").lower()
        settings = signed.get("/api/settings").text
        backup_response = signed.post("/api/settings/backup.json", json={"current_password": "Harsh@123"})
        assert backup_response.status_code == 200
        backup = backup_response.text
        assert code not in settings.lower()
        assert code not in backup.lower()
    finally:
        _restore_default_account()


def test_workspace_backup_contains_reports_but_no_account_secrets():
    signed = _signed_client("127.0.0.31")
    report = signed.post("/api/comparisons/prepared")
    assert report.status_code == 200
    backup = signed.post("/api/settings/backup.json", json={"current_password": "Harsh@123"})
    assert backup.status_code == 200
    body = backup.json()
    assert body["record_count"] >= 1
    assert "comparisons" in body
    assert "password_hash" not in backup.text
    assert "recovery_code_hash" not in backup.text


def test_username_password_validation_rejects_weak_values():
    signed = _signed_client("127.0.0.32")
    try:
        short_password = signed.post("/api/settings/password", json={"current_password": "Harsh@123", "new_password": "short"})
        bad_username = signed.post("/api/settings/username", json={"current_password": "Harsh@123", "new_username": "x!"})
        assert short_password.status_code == 422
        assert bad_username.status_code == 422
    finally:
        _restore_default_account()
