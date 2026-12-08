"""V2 HTTP authorization uses real sessions and CSRF; external calls stay blocked."""

# ruff: noqa: F811

from app.engine import configuration, documents
from app.repositories.database import connection
from tests.test_agent_v2_engine import engine  # noqa: F401
from tests.test_company_roleplays import isolate_external_services, world  # noqa: F401


def mounted(engine):
    w, actors, eid, config = engine
    from app.api.agent_v2 import router

    w.client.app.include_router(router)
    return w, actors, eid, config


def test_generic_endpoints_require_csrf_and_own_the_token(engine):
    w, (_, _, hr, _), eid, _ = mounted(engine)
    browser = w.login("engine-hr@example.org", "permanent-password-123")
    body = {
        "steps": [
            {
                "action": "employee.update",
                "arguments": {"id": eid, "version": 1, "changes": {"name": "HTTP Person"}},
            }
        ]
    }
    csrf = browser.headers.pop("X-CSRF-Token")
    assert browser.post("/api/actions/propose", json=body).status_code == 403
    browser.headers["X-CSRF-Token"] = csrf
    proposal = browser.post("/api/actions/propose", json=body)
    assert proposal.status_code == 200, proposal.text
    token = proposal.json()["token"]
    owner = w.login("engine-owner@example.org", "permanent-password-123")
    assert owner.post(f"/api/actions/{token}/confirm", json={}).status_code == 404
    assert browser.post(f"/api/actions/{token}/confirm", json={}).json()["status"] == "completed"
    schema = browser.get("/api/agent/schema").json()
    assert "employee.create" in schema["actions"]
    assert owner.get("/api/config-studio").status_code == 403


def test_custom_role_uses_compiled_catalog_without_auth_code_change(engine, monkeypatch):
    w, (sa, _, _, employee), eid, config = mounted(engine)
    rules = config["rules"] + [
        {"role": "manager", "resource": "catalog", "action": "read", "scope": "tenant"},
        {
            "role": "manager",
            "resource": "employees",
            "action": "read",
            "scope": "self",
            "pii": False,
        },
    ]
    roles = config["company"]["roles"] + ["manager"]
    with connection() as db:
        configuration.publish(
            db,
            sa,
            {
                "company_md": config["company_md"],
                "rules_md": documents.rules_markdown(rules, roles),
                "expected_version": 1,
            },
        )
        db.execute("UPDATE users SET role='manager' WHERE id=?", (employee["id"],))
    monkeypatch.setenv("FEATURE_AGENT_V2", "true")
    browser = w.login("engine-employee@example.org", "permanent-password-123")
    session = browser.get("/api/auth/session")
    assert session.status_code == 200 and session.json()["user"]["role"] == "manager"
    rows = browser.post("/api/agent/query", json={"entity": "employees", "select": ["id", "name"]})
    assert rows.status_code == 200 and rows.json()["rows"] == [{"id": eid, "name": "Karthik Reddy"}]
    monkeypatch.setenv("FEATURE_AGENT_V2", "false")
    assert browser.get("/api/auth/session").status_code == 403
