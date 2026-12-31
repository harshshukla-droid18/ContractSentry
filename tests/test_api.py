from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.main import app  # noqa: E402

client = TestClient(app, client=("127.0.0.1", 43121), base_url="http://127.0.0.1")
_AUTH = client.post("/api/auth/login", json={"username": "Harsh18", "password": "Harsh@123"})
assert _AUTH.status_code == 200, _AUTH.text
SAMPLES = ROOT / "backend" / "app" / "samples"


def test_health_endpoint():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] in {"ok", "degraded"}


def test_legacy_demo_route_is_not_exposed():
    assert client.post("/api/demo/run").status_code == 404


def test_sample_run_and_report_retrieval():
    response = client.post("/api/comparisons/prepared")
    assert response.status_code == 200
    report = response.json()
    assert report["comparison_id"].startswith("cmp_")
    assert len(report["findings"]) > 0
    stored = client.get(f"/api/comparisons/{report['comparison_id']}")
    assert stored.status_code == 200
    assert stored.json()["release_gate"]["status"] == "BLOCK"


def test_upload_comparison_endpoint():
    baseline = (SAMPLES / "users-v1.yaml").read_bytes()
    candidate = (SAMPLES / "users-v2.yaml").read_bytes()
    response = client.post(
        "/api/comparisons",
        data={"comparison_name": "API test run"},
        files={
            "baseline": ("old.yaml", baseline, "text/yaml"),
            "candidate": ("new.yaml", candidate, "text/yaml"),
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "API test run"


def test_json_export_endpoint():
    created = client.post("/api/comparisons/prepared").json()
    exported = client.get(f"/api/comparisons/{created['comparison_id']}/export.json")
    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith("application/json")
    assert "findings" in exported.json()


def test_invalid_upload_returns_actionable_error():
    invalid = b"not openapi"
    response = client.post(
        "/api/comparisons",
        files={
            "baseline": ("broken.yaml", invalid, "text/yaml"),
            "candidate": ("new.yaml", (SAMPLES / "users-v2.yaml").read_bytes(), "text/yaml"),
        },
    )
    assert response.status_code == 422
    assert any(token in response.json()["detail"].lower() for token in ("openapi", "parse", "document root"))


def test_explanations_fall_back_without_ai_provider(monkeypatch):
    monkeypatch.delenv("CONTRACTSENTRY_AI_BASE_URL", raising=False)
    monkeypatch.delenv("CONTRACTSENTRY_AI_API_KEY", raising=False)
    monkeypatch.delenv("CONTRACTSENTRY_AI_MODEL", raising=False)
    created = client.post("/api/comparisons/prepared").json()
    response = client.post(f"/api/comparisons/{created['comparison_id']}/explanations")
    assert response.status_code == 200
    data = response.json()
    assert data["provider_status"] == "not_configured"
    assert data["explanations"]


def test_static_frontend_assets_are_served():
    assert client.get("/").status_code == 200
    assert "ContractSentry" in client.get("/").text
    assert client.get("/static/styles.css").status_code == 200
    assert client.get("/static/design-system.css").status_code == 200
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/theme-init.js").status_code == 200


def test_settings_disclose_demo_boundaries():
    settings = client.get("/api/settings").json()
    assert settings["storage"]["uploaded_specs_retained"] is False
    assert "PBKDF2" in settings["security"]["authentication"]
    assert settings["security"]["remote_access"] == "loopback-only"
    assert settings["security"]["password_min_length"] == 12
    assert settings["account"]["username"] == "Harsh18"
    assert settings["limits"]["supported_openapi"] == ["3.0.x", "3.1.x"]


def test_history_can_delete_comparison():
    created = client.post("/api/comparisons/prepared").json()
    comparison_id = created["comparison_id"]
    assert client.get(f"/api/comparisons/{comparison_id}").status_code == 200
    deleted = client.request("DELETE", f"/api/comparisons/{comparison_id}", json={"current_password": "Harsh@123"})
    assert deleted.status_code == 200
    assert client.get(f"/api/comparisons/{comparison_id}").status_code == 404



def test_api_security_headers_are_added():
    response = client.get("/api/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cache-control"] == "no-store"


def test_cross_origin_mutation_is_rejected():
    response = client.post("/api/comparisons/prepared", headers={"Origin": "https://attacker.example"})
    assert response.status_code == 403


def test_malformed_origin_is_rejected_safely():
    response = client.post("/api/comparisons/prepared", headers={"Origin": "http://[::1"})
    assert response.status_code == 403
    assert "Cross-origin" in response.json()["detail"]


def test_oversized_request_is_rejected_before_multipart_parsing():
    response = client.post("/api/comparisons/prepared", headers={"Content-Length": str(6 * 1024 * 1024)})
    assert response.status_code == 413


def test_explanations_are_only_generated_by_explicit_post():
    created = client.post("/api/comparisons/prepared").json()
    response = client.get(f"/api/comparisons/{created['comparison_id']}/explanations")
    assert response.status_code == 405
    posted = client.post(f"/api/comparisons/{created['comparison_id']}/explanations")
    assert posted.status_code == 200



def test_non_loopback_client_is_rejected():
    remote_client = TestClient(app, client=("203.0.113.10", 43121), base_url="http://127.0.0.1")
    response = remote_client.get("/api/health")
    assert response.status_code == 403


def test_non_local_host_header_is_rejected():
    response = client.get("/api/health", headers={"Host": "attacker.example"})
    assert response.status_code == 403



def test_sqlite_connection_is_closed_after_context_exit():
    from app.main import get_connection
    connection = None
    with get_connection() as connection:
        connection.execute("SELECT 1")
    from sqlalchemy.exc import ResourceClosedError
    with pytest.raises(ResourceClosedError):
        connection.execute("SELECT 1")



def test_auth_status_and_signed_session_cookie():
    anonymous = TestClient(app, client=("127.0.0.2", 43122), base_url="http://127.0.0.1")
    assert anonymous.get("/api/auth/status").json()["authenticated"] is False
    response = anonymous.post("/api/auth/login", json={"username": "Harsh18", "password": "Harsh@123"})
    assert response.status_code == 200, response.text
    assert response.json()["authenticated"] is True
    cookie = response.headers.get("set-cookie", "").lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert anonymous.get("/api/auth/status").json()["authenticated"] is True
    assert anonymous.get("/api/health").status_code == 200


def test_protected_api_rejects_anonymous_requests():
    anonymous = TestClient(app, client=("127.0.0.3", 43123), base_url="http://127.0.0.1")
    response = anonymous.get("/api/dashboard")
    assert response.status_code == 401
    assert response.json()["detail"].startswith("Authentication required")


def test_invalid_credentials_are_rejected():
    anonymous = TestClient(app, client=("127.0.0.4", 43124), base_url="http://127.0.0.1")
    response = anonymous.post("/api/auth/login", json={"username": "Harsh18", "password": "wrong-password"})
    assert response.status_code == 401
    assert "incorrect" in response.json()["detail"].lower()
    assert anonymous.get("/api/auth/status").json()["authenticated"] is False


def test_logout_revokes_browser_session():
    signed_in = TestClient(app, client=("127.0.0.5", 43125), base_url="http://127.0.0.1")
    assert signed_in.post("/api/auth/login", json={"username": "Harsh18", "password": "Harsh@123"}).status_code == 200
    assert signed_in.get("/api/dashboard").status_code == 200
    assert signed_in.post("/api/auth/logout").status_code == 200
    assert signed_in.get("/api/auth/status").json()["authenticated"] is False
    assert signed_in.get("/api/dashboard").status_code == 401


def test_first_run_dashboard_has_a_prepared_comparison():
    response = client.get("/api/comparisons", params={"q": "Prepared Users API comparison"})
    assert response.status_code == 200
    assert any(item["name"] == "Prepared Users API comparison" for item in response.json()["items"])


def test_login_rate_limit_blocks_repeated_invalid_attempts():
    limited = TestClient(app, client=("127.0.0.6", 43126), base_url="http://127.0.0.1")
    for _ in range(5):
        response = limited.post("/api/auth/login", json={"username": "Harsh18", "password": "incorrect"})
        assert response.status_code == 401
    blocked = limited.post("/api/auth/login", json={"username": "Harsh18", "password": "Harsh@123"})
    assert blocked.status_code == 429



def test_non_ascii_invalid_username_is_rejected_without_server_error():
    anonymous = TestClient(app, client=("127.0.0.7", 43127), base_url="http://127.0.0.1")
    response = anonymous.post("/api/auth/login", json={"username": "用户", "password": "wrong-password"})
    assert response.status_code == 401
