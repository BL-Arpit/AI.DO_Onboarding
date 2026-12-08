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



import mongomock
from fastapi.testclient import TestClient
from app.api import onboarding
from app.core.auth import bootstrap_super_admin
from app.repositories import conversations


@pytest.fixture(autouse=True)
def isolate_external_services(monkeypatch):
    for key in (
        "DATABASE_URL",
        "POSTGRES_URL",
        "POSTGRESQL_URL",
        "MONGODB_URI",
        "QDRANT_URL",
        "GGUF_MODEL_PATH",
        "SUPER_ADMIN_EMAIL",
        "SUPER_ADMIN_PASSWORD",
        "TEST_HR_EMAIL",
        "TEST_HR_PASSWORD",
    ):
        monkeypatch.setenv(key, "")


@pytest.fixture
def world(client, monkeypatch):
    monkeypatch.delenv("GGUF_MODEL_PATH", raising=False)
    monkeypatch.delenv("QDRANT_URL", raising=False)
    coll = mongomock.MongoClient().test.threads
    monkeypatch.setattr(conversations, "collection", lambda: coll)
    sent = {}
    monkeypatch.setattr(onboarding, "invite_config", lambda: None)

    def delivery(_, address, password):
        sent[address] = password
        return True

    monkeypatch.setattr(onboarding, "send_invite", delivery)
    return World(client, monkeypatch, sent)


class World:
    def __init__(self, client, monkeypatch, sent):
        self.client, self.monkeypatch, self.sent = client, monkeypatch, sent
        self.browser_count = 0

    def login(self, email, password=None, activate=False):
        self.browser_count += 1
        b = TestClient(self.client.app, client=("203.0.113." + str(self.browser_count), 50000))
        secret = password or self.sent[email]
        result = b.post("/api/auth/login", json={"email": email, "password": secret})
        assert result.status_code == 200, result.text
        b.headers["X-CSRF-Token"] = result.json()["csrf_token"]
        if activate:
            result = b.post(
                "/api/auth/password",
                json={"old_password": secret, "new_password": "permanent-password-123"},
            )
            assert result.status_code == 200, result.text
            return self.login(email, "permanent-password-123")
        return b

    def chat(self, b, text, **payload):
        created = b.post("/api/conversations")
        assert created.status_code == 201, created.text
        r = b.post(
            "/api/conversations/" + created.json()["id"] + "/turn", json={"text": text, **payload}
        )
        assert r.status_code == 200, r.text
        return r.json()

    def confirm(self, b, thread):
        return self.chat(
            b, "Confirm", action="confirm", confirmation_id=thread["active_confirmation"]
        )

    def company(self, tag):
        email = tag + "-engineer@example.org"
        self.monkeypatch.setenv("SUPER_ADMIN_EMAIL", email)
        self.monkeypatch.setenv("SUPER_ADMIN_PASSWORD", "engineer-password-123")
        bootstrap_super_admin()
        sa = self.login(email, "engineer-password-123")
        d = self.chat(sa, "Invite owner")["messages"][-1]["data"]
        assert d["type"] == "owner_invite" and "schema" not in d
        owner_email = tag + "-owner@example.org"
        p = self.chat(
            sa,
            "Review owner invitation",
            draft_id=d["id"],
            setup={"name": tag, "owner": {"name": "Owner " + tag, "email": owner_email}},
        )
        reply = self.confirm(sa, p)
        assert reply["messages"][-1]["data"]["type"] == "schema_choice"
        tid = reply["messages"][-1]["data"]["id"]
        assert sa.get("/api/auth/session").json()["user"]["tenant_id"] == tid
        owner = self.login(owner_email, activate=True)
        return sa, owner, tid

    def hr(self, owner, tag):
        email = tag + "-hr@example.org"
        p = self.chat(owner, "Appoint HR Nila Rao, " + email)
        self.confirm(owner, p)
        return self.login(email, activate=True)

    def employee(self, hr, email, name="Karthik Reddy"):
        p = self.chat(hr, "Add employee", action="add")
        draft = p["messages"][-1]["data"]
        p = self.chat(
            hr,
            "Review employee details",
            action="add",
            draft_id=draft["id"],
            fields={"name": name, "email": email, "phone": "9876543210"},
        )
        result = self.confirm(hr, p)["messages"][-1]["data"]
        return result["invitations"][0]["id"]

    def account(self, b, email):
        r = b.get("/api/administration/accounts", params={"q": email})
        assert r.status_code == 200, r.text
        return next(a for a in r.json()["accounts"] if a["email"] == email)

    def correct(self, b, account, fields):
        p = self.chat(
            b,
            "Correct account",
            action="account_change",
            payload={"id": account["id"], "revision": account["revision"], "fields": fields},
        )
        return self.confirm(b, p)
