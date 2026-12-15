import pytest
from fastapi.testclient import TestClient

PASSWORD = "test-password-12345678"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "demo")
    monkeypatch.setenv("APP_SECRET", "test-secret-" + ("x" * 40))
    monkeypatch.setenv("APP_URL", "http://testserver")
    monkeypatch.setenv("TRUSTED_HOSTS", "testserver")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "app.sqlite"))
    monkeypatch.setenv("DOCUMENT_MODE", "mock_pan")
    monkeypatch.setenv("BOOTSTRAP_EMAIL", "operator@example.com")
    monkeypatch.setenv("BOOTSTRAP_PASSWORD", PASSWORD)
    from app.main import create_app

    with TestClient(create_app()) as client:
        result = client.post(
            "/api/auth/login",
            json={"email": "operator@example.com", "password": PASSWORD},
        )
        assert result.status_code == 200, result.text
        client.headers["X-CSRF-Token"] = result.json()["csrf_token"]
        yield client


@pytest.fixture(autouse=True)
def block_external_test_http(monkeypatch):
    """Unit/role-play tests must explicitly mock HTTP; never contact real hosts."""
    import httpx

    def denied(self, request):
        raise httpx.ConnectError(
            "External HTTP is disabled in tests; use MockTransport.", request=request
        )

    async def denied_async(self, request):
        raise httpx.ConnectError(
            "External HTTP is disabled in tests; use MockTransport.", request=request
        )

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", denied)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", denied_async)


@pytest.fixture(autouse=True)
def isolated_model_settings(monkeypatch):
    for name in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GROQ_MODEL", "synthetic-tool-model")
