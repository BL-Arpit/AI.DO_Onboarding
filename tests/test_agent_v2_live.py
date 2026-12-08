"""Explicit opt-in provider evaluation; CI never makes real model requests."""

# ruff: noqa: F811
import json
import os
from pathlib import Path

import httpx
import pytest

from app.agent.client import OUTAGE
from app.agent.loop import run
from app.repositories.database import connection
from tests.test_agent_v2_engine import engine  # noqa: F401
from tests.test_company_roleplays import isolate_external_services, world  # noqa: F401

# Captured at collection, before the suite's HTTP-blocking fixture is installed.
REAL_TRANSPORT = httpx.HTTPTransport.handle_request


@pytest.mark.skipif(
    os.getenv("RUN_AGENT_V2_LIVE") != "1" or not os.getenv("GROQ_API_KEY"),
    reason="Requires explicit RUN_AGENT_V2_LIVE=1 and private GROQ_API_KEY",
)
def test_live_model_role_scenarios(engine, monkeypatch, tmp_path):
    _, actors, eid, _ = engine
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", REAL_TRANSPORT)
    scenarios = [
        (actors[0], "wat permissions do i hav? can i appoint hr directly?", None),
        (actors[1], "shw me peopl in my compny plz", None),
        (
            actors[2],
            "wnat to add emploee Rahul Kumar email rahul.live@example.org phone 9876543210",
            "employee.create",
        ),
        (actors[3], "shw my details nd tell if i can see everyones data", None),
    ]
    with connection() as db:
        before = [
            tuple(r) for r in db.execute("SELECT id,name,email,version FROM employees ORDER BY id")
        ]
    results = []
    for actor, prompt, expected in scenarios:
        text, card = run({"_id": "live-" + actor["role"], "messages": []}, {}, prompt, actor)
        with connection() as db:
            trace = json.loads(
                db.execute(
                    "SELECT trace FROM agent_traces WHERE actor=? ORDER BY created DESC LIMIT 1",
                    (actor["id"],),
                ).fetchone()["trace"]
            )
        passed = text != OUTAGE and bool(trace["tools"])
        if expected:
            passed = passed and bool(
                card
                and card.get("type") == "action_proposal"
                and card["steps"][0]["action"] == expected
            )
        results.append(
            {
                "role": actor["role"],
                "prompt": prompt,
                "passed": passed,
                "answer": text,
                "tools": [t.get("name", "validation_error") for t in trace["tools"]],
            }
        )
    with connection() as db:
        assert [
            tuple(r) for r in db.execute("SELECT id,name,email,version FROM employees ORDER BY id")
        ] == before
    output = Path(os.getenv("AGENT_V2_LIVE_OUTPUT", str(tmp_path / "live-eval.json")))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {
                "model": os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b"),
                "pass_rate": sum(r["passed"] for r in results) / len(results),
                "scope": "Four isolated role turns; read/proposal gate, not full workflow certification",
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )
    assert all(r["passed"] for r in results), "See the synthetic role evaluation report."
