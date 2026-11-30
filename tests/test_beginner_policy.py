"""Curiosity/permission role plays; no model call may fabricate policy or identity."""

import pytest
from app.chat import smollm_agent as model
from app.chat.policy_answers import respond
from app.chat.onboarding_agent import Turn
from app.chat.company_plans import execute_plan
from app.repositories.database import connection
from tests.test_company_roleplays import world, isolate_external_services


@pytest.mark.parametrize(
    "question",
    [
        "what is the company name",
        "what is the company names?",
        "What's my company name?",
        "which company am I in?",
        "what is our company called?",
    ],
)
def test_company_questions_are_current_sql_without_groq(world, monkeypatch, question):
    w = world
    sa, owner, tid = w.company("oasis")
    monkeypatch.setenv("CHAT_PROVIDER", "groq")
    monkeypatch.setattr(
        model, "choose", lambda *a: pytest.fail("Company identity must not require Groq")
    )
    reply = w.chat(owner, question)["messages"][-1]
    assert reply["text"] == "Your company is oasis."
    assert reply.get("data") is None


@pytest.mark.parametrize(
    "question",
    [
        "can i change my company name?",
        "Can I change the company name",
        "am I allowed to change the company name?",
        "can you change the company name?",
        "please rename my company name",
        "who can change the company name?",
    ],
)
def test_owner_beginner_questions_never_claim_rename_permission(world, monkeypatch, question):
    w = world
    _, owner, tid = w.company("permissions")
    monkeypatch.setenv("CHAT_PROVIDER", "groq")
    monkeypatch.setattr(
        model, "choose", lambda *a: pytest.fail("Permission question must not require Groq")
    )
    result = w.chat(owner, question)
    assert "super admin" in result["messages"][-1]["text"]
    assert not result["active_confirmation"]
    assert owner.get("/api/organizations/current").json()["name"] == "permissions"


def test_super_admin_incomplete_rename_and_questions_do_not_write(world, monkeypatch):
    w = world
    sa, owner, tid = w.company("unchanged")
    monkeypatch.setenv("CHAT_PROVIDER", "groq")
    monkeypatch.setattr(
        model, "choose", lambda *a: pytest.fail("Curiosity should not require Groq")
    )
    result = w.chat(sa, "can I change the company name?")
    assert "As super admin" in result["messages"][-1]["text"]
    assert not result["active_confirmation"]
    result = w.chat(sa, "can you change the company name?")
    assert "new company name" in result["messages"][-1]["text"]
    assert not result["active_confirmation"]
    result = w.chat(sa, "what do you need from me to rename it?")
    assert "new company name" in result["messages"][-1]["text"]
    # A read question does not cancel or repurpose the rename task.
    assert "unchanged" in w.chat(sa, "what is the company name")["messages"][-1]["text"]
    proposal = w.chat(sa, "New Company")
    assert proposal["active_confirmation"]
    assert sa.get("/api/organizations/current").json()["name"] == "unchanged"
    result = w.confirm(sa, proposal)
    assert "Company renamed to New Company" in result["messages"][-1]["text"]
    assert sa.get("/api/organizations/current").json()["name"] == "New Company"


def test_configuration_card_cannot_be_rewritten_into_false_permissions(monkeypatch):
    monkeypatch.setattr(
        model,
        "_generate",
        lambda *a, **k: pytest.fail("Do not regenerate authoritative policy/config results"),
    )
    result = (
        "Only your super admin can change onboarding settings.",
        {"type": "company_configuration", "configuration": {"name": "Oasis"}},
    )
    assert model.grounded_reply({}, "Can I change company name?", result) == result


def test_missing_rename_from_model_saves_follow_up_state(world):
    w = world
    sa, _, tid = w.company("rename-state")
    user = sa.get("/api/auth/session").json()["user"]
    state = {}
    result = execute_plan({}, state, model.Decision(tool="rename_company", arguments={}), user)
    assert state["task_draft"]["tool"] == "rename_company"
    assert state["task_draft"]["missing"] == ["organization_name"]
    assert "new company name" in result[0]


def test_curiosity_does_not_replace_an_existing_confirmation():
    state = {"pending": {"operation": "schema", "id": "existing"}}
    user = {"role": "super_admin", "tenant_id": "registered"}
    result = respond("can you change the company name?", state, user)
    assert state["pending"]["id"] == "existing"
    assert "already have a proposal" in result[0]


@pytest.mark.parametrize("phrase", ["I don't know", "I am not sure", "not sure"])
def test_indecision_is_not_treated_as_a_new_company_name(phrase):
    state = {"task_draft": {"tool": "rename_company", "missing": ["organization_name"]}}
    result = respond(phrase, state, {"role": "super_admin", "tenant_id": "registered"})
    assert "unchanged" in result[0]
    assert not state.get("pending")


def test_changed_mind_cancels_rename_without_touching_other_actions():
    state = {
        "task_draft": {"tool": "rename_company", "values": {}},
        "pending": {"operation": "company_rename", "id": "rename"},
    }
    result = respond("I changed my mind", state, {"role": "super_admin", "tenant_id": "registered"})
    assert "unchanged" in result[0] and "pending" not in state
