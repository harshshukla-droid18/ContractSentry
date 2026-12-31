from fastapi.testclient import TestClient

from app.main import (
    app,
    _decrypt_totp_secret,
    _get_account,
    _totp_code,
    get_connection,
)
from test_account_lifecycle import _restore_default_account, _signed_client


def test_totp_setup_encrypts_secret_and_login_requires_valid_code():
    signed = _signed_client("127.0.0.81")
    try:
        setup = signed.post("/api/settings/mfa/setup", json={"current_password": "Harsh@123"})
        assert setup.status_code == 200, setup.text
        secret = setup.json()["secret"]
        account = _get_account()
        assert account["mfa_secret_encrypted"] is None
        assert account["mfa_pending_secret_encrypted"] != secret
        assert _decrypt_totp_secret(account["mfa_pending_secret_encrypted"]) == secret

        code = _totp_code(secret)
        confirmed = signed.post("/api/settings/mfa/confirm", json={"totp_code": code})
        assert confirmed.status_code == 200, confirmed.text
        settings = signed.get("/api/settings").json()
        assert settings["account"]["mfa_enabled"] is True
        assert settings["security"]["multi_factor"].startswith("Optional time-based")

        anonymous = TestClient(app, client=("127.0.0.82", 43210), base_url="http://127.0.0.1")
        status = anonymous.get("/api/auth/status").json()
        assert status["mfa_required"] is True
        no_code = anonymous.post("/api/auth/login", json={"username": "Harsh18", "password": "Harsh@123"})
        assert no_code.status_code == 401
        wrong_code = anonymous.post("/api/auth/login", json={"username": "Harsh18", "password": "Harsh@123", "totp_code": "000000"})
        assert wrong_code.status_code == 401

        accepted = anonymous.post("/api/auth/login", json={"username": "Harsh18", "password": "Harsh@123", "totp_code": _totp_code(secret)})
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["mfa_enabled"] is True
        assert anonymous.get("/api/auth/status").json()["mfa_required"] is True
        assert anonymous.get("/api/settings").status_code == 200
    finally:
        _restore_default_account()


def test_totp_can_be_disabled_only_with_password_and_current_code():
    signed = _signed_client("127.0.0.83")
    try:
        setup = signed.post("/api/settings/mfa/setup", json={"current_password": "Harsh@123"})
        secret = setup.json()["secret"]
        assert signed.post("/api/settings/mfa/confirm", json={"totp_code": _totp_code(secret)}).status_code == 200
        bad = signed.post("/api/settings/mfa/disable", json={"current_password": "wrong", "totp_code": _totp_code(secret)})
        assert bad.status_code == 401
        disabled = signed.post("/api/settings/mfa/disable", json={"current_password": "Harsh@123", "totp_code": _totp_code(secret)})
        assert disabled.status_code == 200, disabled.text
        assert signed.get("/api/settings").json()["account"]["mfa_enabled"] is False
    finally:
        _restore_default_account()


def test_password_recovery_clears_enabled_mfa_and_consumes_recovery_code():
    signed = _signed_client("127.0.0.84")
    try:
        setup = signed.post("/api/settings/mfa/setup", json={"current_password": "Harsh@123"})
        secret = setup.json()["secret"]
        assert signed.post("/api/settings/mfa/confirm", json={"totp_code": _totp_code(secret)}).status_code == 200
        recovery = signed.post("/api/settings/recovery-code", json={"current_password": "Harsh@123", "totp_code": _totp_code(secret)}).json()["recovery_code"]
        recovered = TestClient(app, client=("127.0.0.85", 43210), base_url="http://127.0.0.1")
        response = recovered.post("/api/auth/recovery-reset", json={
            "username": "Harsh18", "recovery_code": recovery,
            "new_password": "New-Recovered-Password-2027!",
        })
        assert response.status_code == 200, response.text
        assert recovered.get("/api/settings").json()["account"]["mfa_enabled"] is False
        assert recovered.get("/api/auth/status").json()["mfa_required"] is False
        assert recovered.post("/api/auth/login", json={
            "username": "Harsh18", "password": "New-Recovered-Password-2027!",
        }).status_code == 200
    finally:
        _restore_default_account()


def test_authenticator_secret_never_appears_in_settings_or_backup():
    signed = _signed_client("127.0.0.86")
    try:
        setup = signed.post("/api/settings/mfa/setup", json={"current_password": "Harsh@123"}).json()
        secret = setup["secret"]
        settings_text = signed.get("/api/settings").text
        backup_text = signed.post("/api/settings/backup.json", json={"current_password": "Harsh@123"}).text
        assert secret not in settings_text
        assert secret not in backup_text
    finally:
        _restore_default_account()


def test_mfa_is_required_for_sensitive_account_actions_and_session_revocation():
    signed = _signed_client("127.0.0.87")
    try:
        setup = signed.post("/api/settings/mfa/setup", json={"current_password": "Harsh@123"})
        secret = setup.json()["secret"]
        assert signed.post("/api/settings/mfa/confirm", json={"totp_code": _totp_code(secret)}).status_code == 200

        missing_otp = signed.post("/api/settings/password", json={
            "current_password": "Harsh@123", "new_password": "A-Strong-New-Password-2027!",
        })
        assert missing_otp.status_code == 401
        changed = signed.post("/api/settings/password", json={
            "current_password": "Harsh@123", "new_password": "A-Strong-New-Password-2027!",
            "totp_code": _totp_code(secret),
        })
        assert changed.status_code == 200, changed.text

        missing_recovery_otp = signed.post("/api/settings/recovery-code", json={"current_password": "A-Strong-New-Password-2027!"})
        assert missing_recovery_otp.status_code == 401
        made_recovery = signed.post("/api/settings/recovery-code", json={
            "current_password": "A-Strong-New-Password-2027!", "totp_code": _totp_code(secret),
        })
        assert made_recovery.status_code == 200

        missing_revoke_otp = signed.post("/api/settings/revoke-sessions", json={"current_password": "A-Strong-New-Password-2027!"})
        assert missing_revoke_otp.status_code == 401
        revoked = signed.post("/api/settings/revoke-sessions", json={
            "current_password": "A-Strong-New-Password-2027!", "totp_code": _totp_code(secret),
        })
        assert revoked.status_code == 200
        assert signed.get("/api/dashboard").status_code == 401

        login = signed.post("/api/auth/login", json={
            "username": "Harsh18", "password": "A-Strong-New-Password-2027!", "totp_code": _totp_code(secret),
        })
        assert login.status_code == 200, login.text
    finally:
        _restore_default_account()


def test_backup_export_requires_current_password_and_mfa_when_enabled():
    signed = _signed_client("127.0.0.88")
    try:
        assert signed.post("/api/settings/backup.json", json={"current_password": "wrong"}).status_code == 401
        setup = signed.post("/api/settings/mfa/setup", json={"current_password": "Harsh@123"})
        secret = setup.json()["secret"]
        assert signed.post("/api/settings/mfa/confirm", json={"totp_code": _totp_code(secret)}).status_code == 200
        denied = signed.post("/api/settings/backup.json", json={"current_password": "Harsh@123"})
        assert denied.status_code == 401
        exported = signed.post("/api/settings/backup.json", json={"current_password": "Harsh@123", "totp_code": _totp_code(secret)})
        assert exported.status_code == 200
        assert exported.headers["content-type"].startswith("application/json")
    finally:
        _restore_default_account()


def test_mfa_protects_username_change_report_delete_and_clear_history():
    signed = _signed_client("127.0.0.89")
    try:
        report = signed.post("/api/comparisons/prepared").json()
        setup = signed.post("/api/settings/mfa/setup", json={"current_password": "Harsh@123"})
        secret = setup.json()["secret"]
        assert signed.post("/api/settings/mfa/confirm", json={"totp_code": _totp_code(secret)}).status_code == 200

        denied_username = signed.post("/api/settings/username", json={
            "current_password": "Harsh@123", "new_username": "HarshSecure",
        })
        assert denied_username.status_code == 401
        changed_username = signed.post("/api/settings/username", json={
            "current_password": "Harsh@123", "new_username": "HarshSecure", "totp_code": _totp_code(secret),
        })
        assert changed_username.status_code == 200, changed_username.text

        path = f"/api/comparisons/{report['comparison_id']}"
        denied_delete = signed.request("DELETE", path, json={"current_password": "Harsh@123"})
        assert denied_delete.status_code == 401
        deleted = signed.request("DELETE", path, json={"current_password": "Harsh@123", "totp_code": _totp_code(secret)})
        assert deleted.status_code == 200, deleted.text

        signed.post("/api/comparisons/prepared")
        denied_clear = signed.post("/api/settings/clear-history", json={"current_password": "Harsh@123"})
        assert denied_clear.status_code == 401
        cleared = signed.post("/api/settings/clear-history", json={"current_password": "Harsh@123", "totp_code": _totp_code(secret)})
        assert cleared.status_code == 200, cleared.text
    finally:
        _restore_default_account()
