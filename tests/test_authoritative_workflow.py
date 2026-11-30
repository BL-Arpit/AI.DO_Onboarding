"""Real auth/database role plays; email, Mongo and model outputs are controlled."""

import json
import pytest
import httpx
from app.repositories.database import connection
from app.chat import smollm_agent as model
from app.services import context_index as index
from app.security.policy import vector_filter
from tests.test_company_roleplays import world, isolate_external_services


def test_exact_reported_owner_hr_name_confusion_is_not_identity(world, monkeypatch):
    w = world
    sa, owner, tid = w.company("oasis")
    a = w.account(sa, "oasis-owner@example.org")
    w.correct(sa, a, {"name": "Arpit Sahu"})
    result = owner.post(
        "/api/onboarding/admins",
        json={"name": "Sooryavanshi", "email": "rishikesh.kharade@example.org"},
    )
    assert result.status_code == 200, result.text
    monkeypatch.setenv("CHAT_PROVIDER", "groq")
    monkeypatch.setattr(
        model,
        "choose",
        lambda *a: model.Decision(
            tool="correct_account",
            arguments={"target": "Sooryavanshi", "name": "Rishikesh Kharade"},
        ),
    )
    proposal = w.chat(owner, "Change the name of Sooryavanshi to Rishikesh Kharade")
    assert proposal["active_confirmation"]
    assert "Rishikesh Kharade" in proposal["messages"][-1]["text"]
    w.confirm(owner, proposal)
    # No model request is needed to answer identity, even under a Groq 429 outage.
    monkeypatch.setattr(
        model, "choose", lambda *a: pytest.fail("Identity must read SQL without Groq")
    )
    assert "Arpit Sahu" in w.chat(owner, "what is my name")["messages"][-1]["text"]
    assert "Arpit Sahu" in w.chat(owner, "who is owner")["messages"][-1]["text"]
    assert "Rishikesh Kharade" in w.chat(owner, "what is the hr name")["messages"][-1]["text"]
    assert owner.get("/api/identity").json()["accounts"][0]["name"] == "Arpit Sahu"
    assert w.account(owner, "rishikesh.kharade@example.org")["name"] == "Rishikesh Kharade"


def test_role_matrix_applies_to_http_and_chat(world):
    w = world
    sa, owner, tid = w.company("matrix")
    hr = w.hr(owner, "matrix")
    eid = w.employee(hr, "matrix-employee@example.org")
    employee = w.login("matrix-employee@example.org", activate=True)
    a = w.account(owner, "matrix-employee@example.org")
    # Newly allowed: owner edits employees as well as HR.
    changed = w.correct(owner, a, {"name": "Updated By Owner"})
    assert changed["messages"][-1]["data"]["accounts"][0]["name"] == "Updated By Owner"
    a = w.account(hr, "matrix-employee@example.org")
    w.correct(hr, a, {"name": "Updated By HR"})
    owner_account = w.account(sa, "matrix-owner@example.org")
    assert (
        hr.put(
            "/api/administration/accounts/" + owner_account["id"],
            json={"revision": owner_account["revision"], "fields": {"name": "No"}},
        ).status_code
        == 403
    )
    assert (
        owner.put(
            "/api/administration/accounts/" + owner_account["id"],
            json={"revision": owner_account["revision"], "fields": {"name": "No"}},
        ).status_code
        == 403
    )
    assert employee.get("/api/identity", params={"subject": "owner"}).status_code == 403
    assert hr.get("/api/identity", params={"subject": "owner"}).status_code == 403
    assert employee.get("/api/identity").json()["accounts"][0]["name"] == "Updated By HR"


def test_first_register_company_then_its_one_owner(world, monkeypatch):
    from app.core.auth import bootstrap_super_admin

    w = world
    monkeypatch.setenv("SUPER_ADMIN_EMAIL", "fresh-admin@example.org")
    monkeypatch.setenv("SUPER_ADMIN_PASSWORD", "test-admin-password")
    bootstrap_super_admin()
    sa = w.login("fresh-admin@example.org", "test-admin-password")
    monkeypatch.setenv("CHAT_PROVIDER", "groq")
    monkeypatch.setattr(
        model,
        "choose",
        lambda *a: model.Decision(
            tool="register_company", arguments={"organization_name": "BridgeLabz"}
        ),
    )
    draft = w.chat(sa, "Register BridgeLabz")
    assert sa.get("/api/organizations/setup-state").json()["company_registered"] is False
    w.confirm(sa, draft)
    assert sa.get("/api/organizations/setup-state").json() == {
        "company_registered": True,
        "owner_assigned": False,
    }
    monkeypatch.setattr(
        model,
        "choose",
        lambda *a: model.Decision(
            tool="invite_owner",
            arguments={"name": "Arpit Sahu", "email": "fresh-owner@example.org"},
        ),
    )
    draft = w.chat(sa, "Owner is Arpit Sahu, fresh-owner@example.org")
    assert draft["active_confirmation"]
    w.confirm(sa, draft)
    assert sa.get("/api/organizations/setup-state").json()["owner_assigned"]
    assert sa.post("/api/organizations/register", json={"name": "Other"}).status_code == 409
    assert (
        sa.post(
            "/api/organizations/current/owner",
            json={"owner": {"name": "Other", "email": "other@example.org"}},
        ).status_code
        == 409
    )
    with connection() as db:
        tid = sa.get("/api/auth/session").json()["user"]["tenant_id"]
        assert (
            db.execute(
                "SELECT COUNT(*) AS n FROM users WHERE tenant_id=? AND role='owner'", (tid,)
            ).fetchone()["n"]
            == 1
        )


def test_owner_name_may_equal_hr_name(world):
    w = world
    sa, owner, _ = w.company("same")
    hr = w.hr(owner, "same")
    owner_account = w.account(sa, "same-owner@example.org")
    w.correct(sa, owner_account, {"name": "Nila Rao"})
    hr_account = w.account(owner, "same-hr@example.org")
    w.correct(owner, hr_account, {"name": "Nila Rao"})
    assert owner.get("/api/identity").json()["accounts"][0]["role"] == "owner"
    assert hr.get("/api/identity").json()["accounts"][0]["role"] == "hr_admin"


def test_vector_payload_only_contains_keys_and_role_views(world, monkeypatch):
    w = world
    _, owner, tid = w.company("safe")
    hr = w.hr(owner, "safe")
    eid = w.employee(hr, "safe-person@example.org")
    person = w.account(hr, "safe-person@example.org")
    with connection() as db:
        db.execute(
            "UPDATE employees SET metadata=? WHERE id=?",
            (
                json.dumps(
                    {
                        "department": "Engineering",
                        "bank_account": "SHOULD NEVER EMBED",
                        "private_notes": "SECRET",
                    }
                ),
                eid,
            ),
        )
    safe, payload = index.snapshot("employee", eid, tid)
    encoded = json.dumps((safe, payload))
    assert "Engineering" in encoded
    assert "SHOULD NEVER EMBED" not in encoded and "SECRET" not in encoded
    assert "safe-person@example.org" not in encoded and "phone" not in encoded
    own = owner.get("/api/auth/session").json()["user"]
    hr_user = hr.get("/api/auth/session").json()["user"]
    assert vector_filter(own)["must"][0]["match"]["value"] == tid
    assert vector_filter(hr_user)["must"][1]["match"]["any"] == ["hr_admin", "employee"]
    employee = {**hr_user, "role": "employee", "id": person["id"]}
    assert vector_filter(employee)["must"][-1]["match"]["value"] == person["id"]


def test_outbox_rolls_back_with_write_and_failure_is_retryable(world, monkeypatch):
    w = world
    _, owner, tid = w.company("queue")
    hr = w.hr(owner, "queue")
    eid = w.employee(hr, "queue-person@example.org")
    with connection() as db:
        db.execute(
            "DELETE FROM search_index_outbox WHERE entity_type='employee' AND entity_id=?", (eid,)
        )
    with pytest.raises(RuntimeError):
        with connection() as db:
            index.enqueue(db, "employee", eid, tid)
            raise RuntimeError("simulate write rollback")
    with connection() as db:
        assert (
            db.execute(
                "SELECT 1 FROM search_index_outbox WHERE entity_type='employee' AND entity_id=?",
                (eid,),
            ).fetchone()
            is None
        )
        index.enqueue(db, "employee", eid, tid)
    monkeypatch.setenv("QDRANT_URL", "https://vector.invalid")
    Client = httpx.Client
    monkeypatch.setattr(
        index.httpx,
        "Client",
        lambda **kw: Client(**kw, transport=httpx.MockTransport(lambda r: httpx.Response(503))),
    )
    assert index.drain(tid) == 0
    with connection() as db:
        assert (
            db.execute(
                "SELECT attempts FROM search_index_outbox WHERE entity_type='employee' AND entity_id=?",
                (eid,),
            ).fetchone()["attempts"]
            >= 1
        )
        assert db.execute("SELECT name FROM employees WHERE id=?", (eid,)).fetchone()


def test_stale_or_cross_company_vector_payload_is_not_returned(world, monkeypatch):
    w = world
    _, owner, tid = w.company("freshness")
    hr = w.hr(owner, "freshness")
    eid = w.employee(hr, "freshness-person@example.org")
    snapshot = index.snapshot("employee", eid, tid)
    actor = owner.get("/api/auth/session").json()["user"]
    old_payload = dict(snapshot[1])
    with connection() as db:
        db.execute("UPDATE employees SET name=?,version=version+1 WHERE id=?", ("New Name", eid))
        db.execute(
            "UPDATE users SET name=?,account_version=account_version+1 WHERE id=?",
            ("New Name", old_payload["user_id"]),
        )
    wrong_tenant = {**old_payload, "tenant_id": "another-company"}
    Client = httpx.Client

    def response(request):
        query = json.loads(request.content)
        assert query["filter"]["must"][0]["match"]["value"] == tid
        return httpx.Response(
            200, json={"result": {"points": [{"payload": old_payload}, {"payload": wrong_tenant}]}}
        )

    monkeypatch.setenv("QDRANT_URL", "https://vector.invalid")
    monkeypatch.setattr(index, "embed", lambda text: [0.0] * 64)
    monkeypatch.setattr(
        index.httpx, "Client", lambda **kw: Client(**kw, transport=httpx.MockTransport(response))
    )
    assert index.search("Find employee", actor) == []


def test_successful_index_only_embeds_current_allowlist_and_acknowledges_job(world, monkeypatch):
    w = world
    _, owner, tid = w.company("indexing")
    hr = w.hr(owner, "indexing")
    eid = w.employee(hr, "indexing-person@example.org")
    with connection() as db:
        db.execute("DELETE FROM search_index_outbox WHERE tenant_id=?", (tid,))
        db.execute(
            "UPDATE employees SET metadata=? WHERE id=?",
            (json.dumps({"skills": "Python", "bank_account": "DO_NOT_EMBED"}), eid),
        )
        index.enqueue(db, "employee", eid, tid)
    embedded = []
    monkeypatch.setattr(index, "embed", lambda text: embedded.append(text) or [0.0] * 64)
    monkeypatch.setenv("QDRANT_URL", "https://vector.invalid")
    Client = httpx.Client
    sent = []

    def response(request):
        if request.url.path.endswith("/points"):
            sent.append(json.loads(request.content))
        return httpx.Response(200, json={"result": {}})

    monkeypatch.setattr(
        index.httpx, "Client", lambda **kw: Client(**kw, transport=httpx.MockTransport(response))
    )
    assert index.drain(tid) == 1
    assert "Python" in embedded[0] and "DO_NOT_EMBED" not in embedded[0]
    assert "indexing-person@example.org" not in embedded[0]
    assert sent[0]["points"][0]["payload"]["tenant_id"] == tid
    with connection() as db:
        assert (
            db.execute("SELECT 1 FROM search_index_outbox WHERE tenant_id=?", (tid,)).fetchone()
            is None
        )


def test_unstructured_business_answer_is_rejected_instead_of_becoming_identity(monkeypatch):
    from app.chat import groq_provider
    from fastapi import HTTPException

    monkeypatch.setattr(
        groq_provider, "request", lambda *a, **k: {"content": "Your name is Rishikesh Kharade."}
    )
    with pytest.raises(HTTPException) as caught:
        groq_provider.decide(
            {},
            {},
            "who is owner",
            "owner",
            {},
            model.TOOL_CATALOG,
            model.Arguments.model_json_schema(),
        )
    assert caught.value.status_code == 503


def test_invalid_owner_email_is_rejected_before_assignment(world):
    from app.core.auth import bootstrap_super_admin

    w = world
    w.monkeypatch.setenv("SUPER_ADMIN_EMAIL", "validate-admin@example.org")
    w.monkeypatch.setenv("SUPER_ADMIN_PASSWORD", "validation-password")
    bootstrap_super_admin()
    sa = w.login("validate-admin@example.org", "validation-password")
    assert sa.post("/api/organizations/register", json={"name": "Validation"}).status_code == 200
    assert (
        sa.post(
            "/api/organizations/current/owner",
            json={"owner": {"name": "Owner", "email": "not-an-email"}},
        ).status_code
        == 422
    )
    assert not sa.get("/api/organizations/setup-state").json()["owner_assigned"]
