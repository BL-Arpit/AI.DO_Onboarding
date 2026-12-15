"""Characterize the sole V2 request path through real auth and confirmed actions."""

import json

import httpx
import mongomock
import pytest
from fastapi.testclient import TestClient

from app.agent.client import OUTAGE, LLMClient
from app.repositories.database import connection
from tests.pure_v2_helpers import PASSWORD, PureWorld, employee_snapshot, paused_worker


@pytest.fixture
def pure_world(tmp_path, monkeypatch):
    for name in (
        "DATABASE_URL",
        "POSTGRES_URL",
        "POSTGRESQL_URL",
        "MONGODB_URI",
        "QDRANT_URL",
        "BOOTSTRAP_PASSWORD",
        "TEST_HR_EMAIL",
        "TEST_HR_PASSWORD",
        "AIDO_RESET_ID",
        "AIDO_RESET_CONFIRM",
        "GGUF_MODEL_PATH",
    ):
        monkeypatch.setenv(name, "")
    values = {
        "APP_ENV": "demo",
        "APP_SECRET": "pure-v2-secret-" + "x" * 40,
        "APP_URL": "http://testserver",
        "TRUSTED_HOSTS": "testserver",
        "DATABASE_PATH": str(tmp_path / "pure.sqlite"),
        "DOCUMENT_MODE": "mock_pan",
        "SUPER_ADMIN_EMAIL": "pure-admin@example.org",
        "SUPER_ADMIN_PASSWORD": PASSWORD,
        "FEATURE_AGENT_V2": "false",
        "FEATURE_GOOGLE_LOGIN": "false",
        "FEATURE_OFFER_LETTER": "false",
        "FEATURE_COMPANY_CONFIG_MD": "false",
        "FEATURE_SHEET_VIEWER": "false",
        "GROQ_API_KEY": "synthetic-pure-v2-key",
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    from app.engine import jobs
    from app.repositories import conversations

    monkeypatch.setattr(jobs, "worker", paused_worker)
    mongo = mongomock.MongoClient()
    monkeypatch.setattr(conversations, "collection", lambda: mongo.test.threads)
    monkeypatch.setattr(conversations, "archived_pages", lambda: mongo.test.pages)
    from app.main import create_app

    with TestClient(create_app()) as lifetime:
        world = PureWorld(lifetime.app, monkeypatch)
        administrator = world.login("pure-admin@example.org")
        try:
            yield world, administrator
        finally:
            world.close()


def native_tool(name, arguments):
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "native-call",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
        ],
    }


def model_replay(monkeypatch, replies):
    captured = []

    def respond(request):
        captured.append(json.loads(request.content))
        assert replies, "Unexpected extra provider request"
        message = replies.pop(0)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "tool_calls" if message.get("tool_calls") else "stop",
                        "message": message,
                    }
                ],
                "usage": {"total_tokens": 20},
            },
        )

    client = LLMClient(httpx.MockTransport(respond))
    monkeypatch.setattr("app.agent.loop.LLMClient", lambda: client)
    return captured


def test_v2_is_active_even_with_old_flag_false(pure_world):
    world, administrator = pure_world
    features = administrator.get("/api/features")
    assert features.status_code == 200
    assert features.json()["FEATURE_AGENT_V2"] is True
    schema = administrator.get("/api/agent/schema")
    assert schema.status_code == 200, schema.text
    assert "company.setup" in schema.json()["actions"]


def test_company_setup_is_previewed_then_committed_and_session_refreshes(pure_world):
    world, administrator = pure_world
    before = world.actor(administrator)
    assert before["tenant_id"] == "default"
    proposal = world.proposal(
        administrator,
        "company.setup",
        {
            "name": "Reviewed Company",
            "owner_name": "Reviewed Owner",
            "owner_email": "reviewed-owner@example.org",
        },
    )
    with connection() as db:
        assert not db.execute(
            "SELECT id FROM users WHERE email=?", ("reviewed-owner@example.org",)
        ).fetchone()
        assert not db.execute(
            "SELECT id FROM tenants WHERE name=?", ("Reviewed Company",)
        ).fetchone()
    result = world.confirm(administrator, proposal)
    current = world.actor(administrator)
    assert current["tenant_id"] != "default"
    assert current["role"] == "super_admin"
    with connection() as db:
        owner = dict(
            db.execute(
                "SELECT * FROM users WHERE email=?", ("reviewed-owner@example.org",)
            ).fetchone()
        )
        assert owner["tenant_id"] == current["tenant_id"] and owner["role"] == "owner"
        assert (
            db.execute("SELECT name FROM tenants WHERE id=?", (current["tenant_id"],)).fetchone()[
                "name"
            ]
            == "Reviewed Company"
        )
    assert result["status"] == "completed"


def test_full_role_chain_uses_only_generic_confirmation_endpoints(pure_world):
    world, administrator = pure_world
    owner, hr, employee, tenant, employee_id = world.staff_and_employee(administrator)
    assert [world.actor(b)["role"] for b in (administrator, owner, hr, employee)] == [
        "super_admin",
        "owner",
        "hr_admin",
        "employee",
    ]
    assert all(world.actor(b)["tenant_id"] == tenant for b in (administrator, owner, hr, employee))
    with connection() as db:
        saved = dict(db.execute("SELECT * FROM employees WHERE id=?", (employee_id,)).fetchone())
        assert saved["name"] == "Rahul Kumar" and saved["email"] == "pure-employee@example.org"
        assert db.execute("SELECT count(*) AS n FROM feature_confirmations").fetchone()["n"] == 0


def test_native_question_reads_facts_without_employee_mutation(pure_world, monkeypatch):
    world, administrator = pure_world
    owner, hr, employee, tenant, employee_id = world.staff_and_employee(administrator)
    before = employee_snapshot()
    captured = model_replay(
        monkeypatch,
        [
            native_tool("query_records", {"entity": "employees", "select": ["id", "name"]}),
            {"role": "assistant", "content": "Your employee record is Rahul Kumar."},
        ],
    )
    response, _ = world.chat(employee, "wht is my name, did it change?")
    assert response.status_code == 200, response.text
    answer = response.json()["messages"][-1]
    assert "Rahul Kumar" in answer["text"]
    assert employee_id in captured[1]["messages"][-1]["content"]
    assert employee_snapshot() == before


def test_native_write_proposes_and_cancel_keeps_saved_data(pure_world, monkeypatch):
    world, administrator = pure_world
    owner, hr, employee, tenant, employee_id = world.staff_and_employee(administrator)
    before = employee_snapshot()
    model_replay(
        monkeypatch,
        [
            native_tool(
                "run_action",
                {
                    "action": "employee.update",
                    "arguments": {
                        "id": employee_id,
                        "version": 1,
                        "changes": {"name": "Corrected Rahul"},
                    },
                },
            ),
            {"role": "assistant", "content": "Review the proposed correction."},
        ],
    )
    response, thread = world.chat(hr, "correct rahull name to Corrected Rahul")
    assert response.status_code == 200, response.text
    card = response.json()["messages"][-1]["data"]
    assert card["type"] == "action_proposal"
    assert employee_snapshot() == before
    cancelled = hr.post(f"/api/actions/{card['token']}/cancel")
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    assert employee_snapshot() == before
    replay = hr.post(f"/api/actions/{card['token']}/confirm", json={})
    assert replay.status_code == 409


def test_legacy_structured_turn_is_rejected(pure_world):
    world, administrator = pure_world
    response, _ = world.chat(administrator, "Add employee", action="add")
    assert response.status_code == 422


def test_no_provider_does_not_execute_a_legacy_fallback(pure_world, monkeypatch):
    world, administrator = pure_world
    owner, hr, employee, tenant, employee_id = world.staff_and_employee(administrator)
    before = employee_snapshot()
    monkeypatch.setenv("GROQ_API_KEY", "")
    response, _ = world.chat(hr, "add employee Somebody, somebody@example.org, 9876543210")
    assert response.status_code == 200, response.text
    assert response.json()["messages"][-1]["text"] == OUTAGE
    assert employee_snapshot() == before


def test_token_owner_and_tenant_scope_are_enforced(pure_world):
    world, administrator = pure_world
    owner, hr, employee, tenant, employee_id = world.staff_and_employee(administrator)
    proposal = world.proposal(
        hr,
        "employee.update",
        {"id": employee_id, "version": 1, "changes": {"name": "Own Company Person"}},
    )
    denied = owner.post(f"/api/actions/{proposal['token']}/confirm", json={})
    assert denied.status_code == 404
    # A second authenticated company gets no access, even with the exact record ID.
    from app.core.auth import hasher
    from app.engine import catalog

    with connection() as db:
        db.execute(
            "INSERT INTO tenants(id,name,config,version,created) SELECT 'other-pure','Other Company',config,1,0 FROM tenants WHERE id=?",
            (tenant,),
        )
        db.execute(
            "INSERT INTO users(id,email,name,role,password,tenant_id) VALUES('other-pure-user','other-pure@example.org','Other HR','hr_admin',?,'other-pure')",
            (hasher.hash(PASSWORD),),
        )
        catalog.current(db, "other-pure")
    other = world.login("other-pure@example.org")
    query = other.post(
        "/api/agent/query",
        json={
            "entity": "employees",
            "select": ["id", "name"],
            "filters": [{"field": "id", "op": "eq", "value": employee_id}],
        },
    )
    assert query.status_code == 200 and query.json()["rows"] == []
    forbidden = other.post(
        "/api/actions/propose",
        json={
            "steps": [
                {
                    "action": "employee.update",
                    "arguments": {
                        "id": employee_id,
                        "version": 1,
                        "changes": {"name": "Wrong Company"},
                    },
                }
            ]
        },
    )
    assert forbidden.status_code == 404


def test_core_entry_points_have_no_legacy_chat_imports():
    import ast
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    paths = [
        root / "app/main.py",
        root / "app/api/conversations.py",
        root / "app/services/agent_entry.py",
        *sorted((root / "app/agent").glob("*.py")),
    ]
    forbidden = []
    for path in paths:
        for node in ast.walk(ast.parse(path.read_text())):
            names = (
                [alias.name for alias in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            )
            forbidden.extend(
                f"{path.relative_to(root)}:{node.lineno}:{name}"
                for name in names
                if name == "app.chat" or name.startswith("app.chat.")
            )
    assert forbidden == []


def test_old_feature_confirmation_workflows_are_not_mounted(pure_world):
    world, administrator = pure_world
    paths = set(world.app.openapi()["paths"])
    assert "/api/actions/{token}/confirm" in paths
    assert "/api/offers/confirm" not in paths
    assert "/api/employment/confirm" not in paths
    assert "/api/company-config/apply" not in paths
    assert "/api/feature-actions/{token}" not in paths


def saved_facts(world, browser, resource, record_id=None):
    from app.agent.tools import invoke

    arguments = {"resource": resource}
    if record_id:
        arguments["record_id"] = record_id
    facts, card = invoke("read_saved_facts", arguments, world.actor(browser), {}, {})
    assert card is None
    return facts


def test_saved_facts_scope_offers_requests_and_onboarding(pure_world):
    from fastapi import HTTPException

    from app.engine import records

    world, administrator = pure_world
    _, hr, employee, tenant, employee_id = world.staff_and_employee(administrator)
    result = world.apply(
        hr,
        "employee.create",
        {
            "values": {
                "name": "Other Employee",
                "email": "second@example.org",
                "phone": "9876543211",
            }
        },
    )
    second_id = result["completed"][0]["result"]["id"]
    second = world.activate("second@example.org")
    world.apply(employee, "request.create", {"message": "Please correct my phone"})
    world.apply(second, "request.create", {"message": "Please correct my name"})
    hr_id = world.actor(hr)["id"]
    user_id = world.actor(employee)["id"]
    with connection() as db:
        records.ensure(db)
        for identifier, person, version, status, delivery in (
            ("own-published", employee_id, 1, "sent", "gmail_accepted"),
            ("own-draft", employee_id, 2, "draft", "not_sent"),
            ("second-published", second_id, 1, "sent", "gmail_accepted"),
            ("foreign-published", employee_id, 1, "sent", "gmail_accepted"),
        ):
            db.execute(
                "INSERT INTO offer_letters(id,tenant_id,employee_id,letter_version,revision,status,delivery,reference,terms,created_at,updated_at,valid_until,created_by) VALUES(?,?,?,?,1,?,?,?,?,0,0,'2099-01-01',?)",
                (
                    identifier,
                    "foreign-tenant" if identifier.startswith("foreign") else tenant,
                    person,
                    version,
                    status,
                    delivery,
                    identifier,
                    "{}",
                    hr_id,
                ),
            )
        db.execute(
            "INSERT INTO employee_requests(id,tenant_id,employee_id,user_id,message,fields,before_values,status,created) VALUES('foreign-request','foreign-tenant',?,?,'Private other tenant','{}','{}','pending',0)",
            (employee_id, user_id),
        )
    assert {row["id"] for row in saved_facts(world, employee, "offers")["offers"]} == {
        "own-published"
    }
    assert {row["id"] for row in saved_facts(world, hr, "offers")["offers"]} == {
        "own-published",
        "own-draft",
        "second-published",
    }
    assert saved_facts(world, employee, "offers", second_id) == {"offers": []}
    own_requests = saved_facts(world, employee, "requests")["requests"]
    assert len(own_requests) == 1 and own_requests[0]["employee_id"] == employee_id
    assert len(saved_facts(world, hr, "requests")["requests"]) == 2
    assert saved_facts(world, employee, "requests", second_id) == {"requests": []}
    assert saved_facts(world, employee, "onboarding")["id"] == employee_id
    assert saved_facts(world, hr, "onboarding", second_id)["id"] == second_id
    with pytest.raises(HTTPException) as denied:
        saved_facts(world, employee, "onboarding", second_id)
    assert denied.value.status_code in (403, 404)
    with pytest.raises(HTTPException) as missing:
        saved_facts(world, hr, "onboarding", "foreign-record")
    assert missing.value.status_code == 404


def test_invitation_resend_is_confirmed_and_never_resets_activated_account(pure_world):
    world, administrator = pure_world
    owner, _ = world.setup_company(administrator)
    world.apply(owner, "invite.hr_admin", {"name": "Pending HR", "email": "pending@example.org"})
    world.deliver()
    with connection() as db:
        target = dict(
            db.execute("SELECT * FROM users WHERE email='pending@example.org'").fetchone()
        )
        count = db.execute("SELECT COUNT(*) AS n FROM jobs").fetchone()["n"]
    proposal = world.proposal(owner, "invitation.resend", {"id": target["id"]})
    with connection() as db:
        assert db.execute("SELECT COUNT(*) AS n FROM jobs").fetchone()["n"] == count
        assert (
            db.execute("SELECT password FROM users WHERE id=?", (target["id"],)).fetchone()[
                "password"
            ]
            == target["password"]
        )
    world.confirm(owner, proposal)
    activated = world.activate("pending@example.org")
    with connection() as db:
        current = dict(db.execute("SELECT * FROM users WHERE id=?", (target["id"],)).fetchone())
        count = db.execute("SELECT COUNT(*) AS n FROM jobs").fetchone()["n"]
    response = owner.post(
        "/api/actions/propose",
        json={"steps": [{"action": "invitation.resend", "arguments": {"id": target["id"]}}]},
    )
    assert response.status_code == 409, response.text
    assert world.actor(activated)["id"] == target["id"]
    with connection() as db:
        after = dict(db.execute("SELECT * FROM users WHERE id=?", (target["id"],)).fetchone())
        assert (after["password"], after["must_change"]) == (current["password"], 0)
        assert db.execute("SELECT COUNT(*) AS n FROM jobs").fetchone()["n"] == count


def test_identity_unlink_requires_password_and_confirmation(pure_world, monkeypatch):
    world, administrator = pure_world
    owner, _ = world.setup_company(administrator)
    actor_id = world.actor(owner)["id"]
    monkeypatch.setenv("FEATURE_GOOGLE_LOGIN", "true")

    def propose():
        return owner.post(
            "/api/actions/propose", json={"steps": [{"action": "identity.unlink", "arguments": {}}]}
        )

    missing = propose()
    assert missing.status_code == 409, missing.text
    with connection() as db:
        db.execute(
            "INSERT INTO user_identities(user_id,provider,subject,email,linked_at) VALUES(?,'google','synthetic-subject','pure-owner@example.org',0)",
            (actor_id,),
        )
        db.execute("UPDATE users SET password_set=0 WHERE id=?", (actor_id,))
    no_password = propose()
    assert no_password.status_code == 409, no_password.text
    with connection() as db:
        db.execute("UPDATE users SET password_set=1 WHERE id=?", (actor_id,))
    proposal = world.proposal(owner, "identity.unlink", {})
    assert world.actor(owner)["id"] == actor_id
    with connection() as db:
        assert db.execute("SELECT 1 FROM user_identities WHERE user_id=?", (actor_id,)).fetchone()
    world.confirm(owner, proposal)
    assert owner.get("/api/auth/session").status_code == 401
    with connection() as db:
        assert not db.execute(
            "SELECT 1 FROM user_identities WHERE user_id=?", (actor_id,)
        ).fetchone()
        assert (
            db.execute("SELECT google_link_blocked FROM users WHERE id=?", (actor_id,)).fetchone()[
                "google_link_blocked"
            ]
            == 1
        )
    assert world.actor(world.login("pure-owner@example.org"))["id"] == actor_id


def test_archiving_revokes_access_and_restore_requires_new_review(pure_world):
    from app.engine.readers import read

    w, sa = pure_world
    owner, hr, employee, tenant, eid = w.staff_and_employee(sa, "archive")
    with connection() as db:
        before = dict(db.execute("SELECT * FROM employees WHERE id=?", (eid,)).fetchone())
    proposal = w.proposal(hr, "employee.archive", {"id": eid, "version": before["version"]})
    assert employee.get("/api/auth/session").status_code == 200
    w.confirm(hr, proposal)
    assert employee.get("/api/auth/session").status_code == 401
    assert (
        employee.post(
            "/api/auth/login", json={"email": "archive-employee@example.org", "password": PASSWORD}
        ).status_code
        == 401
    )
    actor = w.actor(hr)
    with connection() as db:
        archived = read(db, actor, "archived_employees")["employees"]
        assert [row["id"] for row in archived] == [eid]
        version = archived[0]["version"]
    w.apply(hr, "employee.restore", {"id": eid, "version": version})
    restored = w.login("archive-employee@example.org")
    assert w.actor(restored)["restricted"]
    with connection() as db:
        row = db.execute("SELECT * FROM employees WHERE id=?", (eid,)).fetchone()
        assert row["deleted_at"] is None and row["status"] == "draft"
        assert row["employment_status"] == "inactive"
