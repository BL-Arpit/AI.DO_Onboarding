"""Replay native model calls through the real bounded client and engine."""

# ruff: noqa: F811

import json

import httpx
import pytest

from app.agent.client import OUTAGE, LLMClient
from app.agent.loop import run
from app.engine import actions
from app.repositories.database import connection
from tests.test_agent_v2_engine import engine  # noqa: F401
from tests.test_company_roleplays import isolate_external_services, world  # noqa: F401


def replay(monkeypatch, replies, captured):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-v2-key")

    def respond(request):
        captured.append(json.loads(request.content))
        value = replies.pop(0)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "tool_calls" if value.get("tool_calls") else "stop",
                        "message": value,
                    }
                ],
                "usage": {"total_tokens": 20},
            },
        )

    return LLMClient(httpx.MockTransport(respond))


def tool(name, arguments):
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "call",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
        ],
    }


def test_read_tools_return_facts_to_model_and_trace_scope(engine, monkeypatch):
    _, (_, _, hr, _), eid, _ = engine
    captured = []
    client = replay(
        monkeypatch,
        [
            tool("query_records", {"entity": "employees", "select": ["id", "name"]}),
            {"content": "Karthik Reddy is the matching employee."},
        ],
        captured,
    )
    answer, card = run({"_id": "test", "messages": []}, {}, "who is here?", hr, client)
    assert "Karthik" in answer and card is None
    assert eid in captured[1]["messages"][-1]["content"]
    with connection() as db:
        trace = db.execute(
            "SELECT * FROM agent_traces WHERE tenant_id=? AND actor=?", (hr["tenant_id"], hr["id"])
        ).fetchone()
        assert trace and "synthetic-v2-key" not in trace["trace"]


def test_typo_plan_proposes_without_writing_then_model_cancels(engine, monkeypatch):
    _, (_, _, hr, _), eid, _ = engine
    captured = []
    plan = {
        "action": "employee.update",
        "arguments": {"id": eid, "version": 1, "changes": {"name": "Rahul"}},
    }
    state = {}
    client = replay(
        monkeypatch,
        [tool("run_action", plan), {"content": "Review the proposed name correction."}],
        captured,
    )
    text, card = run({"_id": "test", "messages": []}, state, "plz fix rahull name", hr, client)
    assert card["type"] == "action_proposal"
    with connection() as db:
        assert (
            db.execute("SELECT name FROM employees WHERE id=?", (eid,)).fetchone()["name"]
            != "Rahul"
        )
        trace = db.execute(
            "SELECT trace FROM agent_traces WHERE actor=? ORDER BY created DESC LIMIT 1",
            (hr["id"],),
        ).fetchone()["trace"]
        assert card["token"] not in trace
    cancel = replay(
        monkeypatch,
        [tool("cancel_pending", {}), {"content": "The proposed change is cancelled."}],
        captured,
    )
    text, result = run({"_id": "test", "messages": []}, state, "nah dont do it", hr, cancel)
    assert "agent_pending" not in state
    with pytest.raises(Exception):
        actions.confirm(hr, card["token"])


def test_tool_schema_validation_repairs_once_without_execute(engine, monkeypatch):
    _, (_, _, hr, _), eid, _ = engine
    captured = []
    client = replay(
        monkeypatch,
        [
            tool("query_records", {"sql": "DROP TABLE users"}),
            tool("describe_schema", {}),
            {"content": "Which detail would you like to check?"},
        ],
        captured,
    )
    text, card = run({"_id": "repair", "messages": []}, {}, "show something", hr, client)
    assert "validation_error" in captured[1]["messages"][-1]["content"]
    assert card is None and text.startswith("Which")
    with connection() as db:
        assert db.execute("SELECT id FROM users LIMIT 1").fetchone()


def test_outage_does_not_fallback_to_old_engine(engine, monkeypatch):
    _, (_, _, hr, _), eid, _ = engine
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    text, card = run({"_id": "outage", "messages": []}, {}, "add a person", hr)
    assert text == OUTAGE and card["status"] == "blocked"


def test_agent_v2_disabled_by_default():
    import os

    from app.core.features import enabled

    assert not os.getenv("FEATURE_AGENT_V2")
    assert not enabled("FEATURE_AGENT_V2")


def test_confirmed_write_keeps_truthful_result_when_summary_model_fails(engine, monkeypatch):
    _, (_, _, hr, _), eid, _ = engine
    plan = [
        {
            "action": "employee.update",
            "arguments": {"id": eid, "version": 1, "changes": {"name": "Saved Person"}},
        }
    ]
    proposal = actions.propose(hr, plan)
    state = {"agent_pending": proposal}
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-v2-key")
    calls = []

    def respond(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {"finish_reason": "tool_calls", "message": tool("confirm_pending", {})}
                    ]
                },
            )
        return httpx.Response(503)

    text, card = run(
        {"_id": "confirm-outage", "messages": []},
        state,
        "yes do it",
        hr,
        LLMClient(httpx.MockTransport(respond)),
    )
    assert text == OUTAGE
    assert card["type"] == "action_result" and card["status"] == "completed"
    assert "agent_pending" not in state
    with connection() as db:
        assert (
            db.execute("SELECT name FROM employees WHERE id=?", (eid,)).fetchone()["name"]
            == "Saved Person"
        )


def test_ui_confirmation_is_reconciled_before_the_next_model_turn(engine, monkeypatch):
    _, (_, _, hr, _), eid, _ = engine
    proposal = actions.propose(
        hr,
        [
            {
                "action": "employee.update",
                "arguments": {"id": eid, "version": 1, "changes": {"name": "Saved in UI"}},
            }
        ],
    )
    state = {"agent_pending": proposal}
    actions.confirm(hr, proposal["token"])
    captured = []
    client = replay(monkeypatch, [{"content": "The name change was saved."}], captured)
    thread = {
        "_id": "ui-confirm",
        "messages": [
            {"role": "user", "text": "change old name"},
            {"role": "assistant", "text": "Review this pending change"},
        ],
    }
    run(thread, state, "is it saved?", hr, client)
    context = json.loads(captured[0]["messages"][-1]["content"])["context"]
    assert context["pending"] is None and context["recent_action_result"]["status"] == "completed"
    assert "agent_pending" not in state
    assert len(captured[0]["messages"]) == 2
