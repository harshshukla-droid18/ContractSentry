from app.ai import ai_config


def test_ai_config_allows_https_provider(monkeypatch):
    monkeypatch.setenv("CONTRACTSENTRY_AI_BASE_URL", "https://api.example.com/v1/")
    monkeypatch.setenv("CONTRACTSENTRY_AI_API_KEY", "test-key")
    monkeypatch.setenv("CONTRACTSENTRY_AI_MODEL", "test-model")
    assert ai_config()["base_url"] == "https://api.example.com/v1"


def test_ai_config_allows_exact_local_http_hosts(monkeypatch):
    monkeypatch.setenv("CONTRACTSENTRY_AI_BASE_URL", "http://127.0.0.1:1234/v1")
    monkeypatch.setenv("CONTRACTSENTRY_AI_API_KEY", "test-key")
    monkeypatch.setenv("CONTRACTSENTRY_AI_MODEL", "test-model")
    assert ai_config() is not None


def test_ai_config_rejects_prefix_hostname_bypass(monkeypatch):
    monkeypatch.setenv("CONTRACTSENTRY_AI_BASE_URL", "http://127.0.0.1.attacker.example/v1")
    monkeypatch.setenv("CONTRACTSENTRY_AI_API_KEY", "test-key")
    monkeypatch.setenv("CONTRACTSENTRY_AI_MODEL", "test-model")
    assert ai_config() is None


def test_ai_config_rejects_url_credentials_and_query(monkeypatch):
    for url in (
        "https://user:pass@api.example.com/v1",
        "https://api.example.com/v1?redirect=http://127.0.0.1",
        "https://api.example.com/v1#fragment",
        "http://api.example.com/v1",
    ):
        monkeypatch.setenv("CONTRACTSENTRY_AI_BASE_URL", url)
        monkeypatch.setenv("CONTRACTSENTRY_AI_API_KEY", "test-key")
        monkeypatch.setenv("CONTRACTSENTRY_AI_MODEL", "test-model")
        assert ai_config() is None
