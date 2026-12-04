"""Desired behavior for the recorded roleplay failures, through actual auth/state handlers."""

# ruff: noqa: F811 -- fixtures are imported explicitly for pytest discovery
import json

import pytest
from fastapi import HTTPException

from app.chat import smollm_agent
from app.chat.smollm_agent import Decision
from app.repositories import conversations
from tests.test_company_roleplays import isolate_external_services, world  # noqa: F401
from tests.test_v2_offers import offer_world, terms  # noqa: F401


def actors(w, tag):
    sa, owner, _ = w.company(tag)
    hr = w.hr(owner, tag)
    w.employee(hr, tag + "-employee@example.org")
    employee = w.login(tag + "-employee@example.org", activate=True)
    return sa, owner, hr, employee


def test_cancel_does_not_submit_or_reintroduce_cancelled_history(world, monkeypatch):
    w = world
    _, _, _, employee = actors(w, "cancel-fixed")
    pending = w.chat(employee, "Ask HR to change my name to Changed By Accident")
    old_id = pending["active_confirmation"]
    assert old_id
    monkeypatch.setenv("CHAT_PROVIDER", "groq")
    monkeypatch.setattr(
        smollm_agent, "choose", lambda *a: pytest.fail("Cancellation must bypass model")
    )
    cancelled = w.chat(employee, "no cancel it")
    assert not cancelled["active_confirmation"] and not cancelled["active_draft"]
    w.chat(employee, "yes")
    assert employee.get("/api/administration/requests").json()["requests"] == []
    stale = w.chat(employee, "Confirm", action="confirm", confirmation_id=old_id)
    assert not stale["active_confirmation"]
    assert employee.get("/api/administration/requests").json()["requests"] == []

    def grounded(thread, state, text, role):
        assert "Changed By Accident" not in json.dumps(thread.get("messages", []))
        assert not state.get("pending")
        return Decision(tool="capabilities", arguments={})

    monkeypatch.setattr(smollm_agent, "choose", grounded)
    w.chat(employee, "tell me the safe next step")


def test_cancel_clears_every_role_and_respects_stale_card(world, monkeypatch):
    w = world
    people = actors(w, "cancel-roles")
    monkeypatch.setenv("CHAT_PROVIDER", "groq")
    monkeypatch.setattr(smollm_agent, "choose", lambda *a: pytest.fail("Cancel must bypass model"))
    for browser in people:
        cid = browser.post("/api/conversations").json()["id"]
        state = {
            "pending": {"id": "a" * 32},
            "draft": {"id": "b" * 32},
            "task_draft": {"tool": "employee_draft"},
            "hr_invite": {"name": "Old"},
            "setup": {},
            "schema_chat": {},
            "last_plan": {"tool": "employee_draft"},
        }
        conversations.collection().update_one({"_id": cid}, {"$set": {"state": state}})
        result = w.chat(browser, "Cancel", action="cancel", confirmation_id="c" * 32)
        assert result["active_confirmation"] == "a" * 32
        result = w.chat(browser, "cancel please")
        assert (
            not result["active_confirmation"]
            and not result["active_draft"]
            and not result["active_setup"]
        )
        stored = conversations.collection().find_one({"_id": cid})["state"]
        assert not set(stored) & set(state)


def test_typo_draft_correction_and_questions_do_not_corrupt_state(world):
    w = world
    _, owner, hr, _ = actors(w, "draft-fixed")
    draft = w.chat(hr, "add employe")["messages"][-1]["data"]
    assert draft["fields"]["name"] == ""
    assert w.chat(hr, "add employee")["messages"][-1]["data"]["fields"]["name"] == ""
    result = w.chat(hr, "wait no can u just chang name to Ravi??")
    assert result["messages"][-1]["data"]["fields"]["name"] == "Ravi"
    cid = result["id"]
    conversations.collection().update_one(
        {"_id": cid}, {"$set": {"state.draft.fields.metadata": {"department": "Engineering"}}}
    )
    result = w.chat(hr, "change name to Ravi Kumar")
    assert result["messages"][-1]["data"]["fields"]["metadata"] == {"department": "Engineering"}
    before = conversations.collection().find_one({"_id": cid})["state"]
    answer = w.chat(hr, "i dont know what joining date means")
    assert "expected to start work" in answer["messages"][-1]["text"]
    assert conversations.collection().find_one({"_id": cid})["state"] == before
    answer = w.chat(hr, "what is offer latter? make one for Karthik")
    assert "not enabled" in answer["messages"][-1]["text"]
    assert conversations.collection().find_one({"_id": cid})["state"] == before
    assert "HR" in w.chat(owner, "hello what can i do?")["messages"][-1]["text"]
    invitation = w.chat(owner, "apoint HR Neha Rao, typo-hr@example.org")
    assert invitation["active_confirmation"]
    status = w.chat(owner, "is she added?")
    assert status["active_confirmation"] == invitation["active_confirmation"]
    assert "not been saved or sent" in status["messages"][-1]["text"]
    assert "typo-hr@example.org" not in w.sent
    w.chat(owner, "cancel please")
    w.chat(hr, "cancel please")
    assert not w.chat(hr, "yes")["active_confirmation"]


def test_employee_questions_are_read_only_and_status_is_grounded(world, monkeypatch):
    w = world
    sa, owner, _, employee = actors(w, "questions-fixed")
    monkeypatch.setenv("CHAT_PROVIDER", "groq")
    monkeypatch.setattr(
        smollm_agent, "choose", lambda *a: pytest.fail("Known read question should bypass model")
    )
    for question in [
        "Can I change my own salary?",
        "Can I change my own name in the system to show my title?",
        "is uploading same as submitting?",
        "is my name Nila now?",
    ]:
        r = w.chat(employee, question)
        assert not r["active_confirmation"] and not r["active_draft"]
    r = w.chat(employee, "wat documnts do u need")
    assert r["messages"][-1]["data"]["type"] == "profile"
    r = w.chat(employee, "submt to hrr")
    assert not r["active_confirmation"]  # no documents uploaded
    assert r["messages"][-1]["data"]["type"] == "profile"
    r = w.chat(employee, "what is status of my request")
    assert r["messages"][-1]["data"] == {"type": "requests", "requests": []}
    r = w.chat(sa, "can i appoint HR? Also can i change the company name to Live Swarm Inc?")
    assert "owner" in r["messages"][-1]["text"] and "rename" in r["messages"][-1]["text"]
    assert not r["active_confirmation"]
    assert "Owner questions-fixed" in w.chat(owner, "is my name Nila now?")["messages"][-1]["text"]


def test_empty_model_correction_is_not_a_proposal(world, monkeypatch):
    w = world
    _, _, _, employee = actors(w, "empty-fixed")
    monkeypatch.setenv("CHAT_PROVIDER", "groq")
    for tool in ["update_my_profile", "request_hr"]:
        monkeypatch.setattr(
            smollm_agent, "choose", lambda *a, tool=tool: Decision(tool=tool, arguments={})
        )
        r = w.chat(employee, "change my contact details")
        assert not r["active_confirmation"]
        assert "new value" in r["messages"][-1]["text"]


def test_provider_block_is_typed_and_rolls_back_planner_state(world, monkeypatch):
    w = world
    _, owner, _, _ = actors(w, "quota-fixed")
    cid = owner.post("/api/conversations").json()["id"]
    before = conversations.collection().find_one({"_id": cid})["state"]
    monkeypatch.setenv("CHAT_PROVIDER", "groq")

    def blocked(thread, state, *args):
        state["task_draft"] = {"tool": "invite_hr", "values": {"name": "Should not persist"}}
        raise HTTPException(
            429, "Temporarily rate limited. No action was executed.", headers={"Retry-After": "2"}
        )

    monkeypatch.setattr(smollm_agent, "choose", blocked)
    r = w.chat(owner, "appoint Jane in HR")
    assert r["turn_outcome"] == {
        "type": "provider_blocked",
        "status": "blocked",
        "retry_after": "2",
    }
    assert r["messages"][-1]["data"] == r["turn_outcome"]
    assert conversations.collection().find_one({"_id": cid})["state"] == before

    def resumed(thread, state, *args):
        assert "appoint Jane in HR" not in json.dumps(thread["messages"])
        return Decision(tool="capabilities", arguments={})

    monkeypatch.setattr(smollm_agent, "choose", resumed)
    w.chat(owner, "tell me the next step")


def test_offer_required_text_is_trimmed_and_blank_text_cannot_render(offer_world):
    w, sa, owner, hr, employee, eid = offer_world
    person = hr.get("/api/onboarding/employees/" + eid).json()
    for field in [
        "designation",
        "department",
        "work_location",
        "reporting_manager",
        "probation",
        "working_hours",
        "leave_policy",
        "notice_period",
    ]:
        r = hr.post(
            "/api/offers/employee/" + eid + "/generate/preview",
            json={"employee_version": person["version"], "terms": {**terms(), field: "   "}},
        )
        assert r.status_code == 422, (field, r.text)
    r = hr.post(
        "/api/offers/employee/" + eid + "/generate/preview",
        json={
            "employee_version": person["version"],
            "terms": {**terms(), "compensation": [{"label": " ", "annual_amount": "600000.00"}]},
        },
    )
    assert r.status_code == 422
