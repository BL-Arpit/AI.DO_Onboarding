"""Regression checks for trace continuity, isolation and privacy."""

import json
import pytest


@pytest.fixture(autouse=True)
def json_mode(monkeypatch):
    monkeypatch.setenv("LOG_FORMAT", "json")


from test_api import client, add


def events(capsys):
    return [
        json.loads(line)
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("{")
    ]


def test_review_trace(client, capsys, monkeypatch):
    monkeypatch.setenv("TELEMETRY_ENABLED", "true")
    events(capsys)
    proposal = add(client, "SensitiveExample")
    token = proposal.json()["proposal"]
    before = proposal.headers["x-trace-id"]
    result = client.post("/api/actions/" + token + "/confirm", json={})
    after = result.headers["x-trace-id"]
    assert before != after
    logs = events(capsys)
    assert all(r["trace_id"] in (before, after) for r in logs)
    assert any(r.get("db_count") for r in logs)
    assert any(r.get("operation") == "employee.create" for r in logs)
    decision = next(r for r in logs if r["name"] == "review.decision")
    assert decision["origin_trace"] == before and decision["trace_id"] == after
    assert all(
        not r["parent_span_id"]
        or any(
            p["span_id"] == r["parent_span_id"] and p["trace_id"] == r["trace_id"]
            for p in logs
        )
        for r in logs
    )
    assert not any(
        x in json.dumps(logs)
        for x in [
            token,
            "SensitiveExample",
            "example.org",
            client.headers["x-csrf-token"],
        ]
    )


def test_failures_and_disable(client, capsys, monkeypatch):
    monkeypatch.setenv("TELEMETRY_ENABLED", "true")
    events(capsys)
    r = client.get("/api/files/private-value")
    assert r.status_code == 404
    logs = events(capsys)
    assert "private-value" not in json.dumps(logs)
    assert any(e.get("http_status") == 404 and e["outcome"] == "error" for e in logs)
    monkeypatch.setenv("TELEMETRY_ENABLED", "false")
    assert "x-trace-id" not in client.get("/api/schema").headers
    assert not events(capsys)


def test_graph_trace(client, capsys, monkeypatch):
    from test_api import test_approval_from_chat

    monkeypatch.setenv("TELEMETRY_ENABLED", "true")
    events(capsys)
    test_approval_from_chat(client, monkeypatch)
    logs = events(capsys)
    root = next(r["trace_id"] for r in logs if r["name"] == "chat.turn")
    names = {r["name"] for r in logs if r["trace_id"] == root}
    assert {
        "workflow",
        "graph.infer",
        "graph.execute",
        "graph.review",
        "tool.dispatch",
        "model.call",
        "review.preview",
    } <= names
    assert "someone@example.org" not in json.dumps(logs)


def test_rate_limit_safe(client, monkeypatch, capsys):
    import httpx
    from aido.intelligence.providers import provider_failure
    from aido.observability.telemetry import span

    monkeypatch.setenv("TELEMETRY_ENABLED", "true")
    events(capsys)
    with span("graph.infer"):
        req = httpx.Request("POST", "https://example.org")
        err = httpx.HTTPStatusError(
            "private",
            request=req,
            response=httpx.Response(429, json={"error": {"code": "private"}}),
        )
        assert provider_failure(err, [])["error_code"] == "model_rate_limit"
    logs = events(capsys)
    assert logs[0]["provider_http_status"] == 429 and "private" not in json.dumps(logs)


def test_pretty(client, monkeypatch, capsys):
    from test_api import test_approval_from_chat

    monkeypatch.setenv("LOG_FORMAT", "pretty")
    events(capsys)
    test_approval_from_chat(client, monkeypatch)
    log = capsys.readouterr().out
    assert log.count("AI.DO | WORKFLOW EXECUTION") == 1
    assert all(
        label in log
        for label in (
            "IST",
            "Trace ID",
            "LangGraph workflow",
            "MODEL METRICS",
            "DATABASE METRICS",
            "Total latency",
            "review_ref",
            "origin_trace",
        )
    )
    assert "someone@example.org" not in log and "Add a person" not in log


def test_compact(client, monkeypatch, capsys):
    monkeypatch.setenv("LOG_FORMAT", "compact")
    events(capsys)
    res = client.get("/api/files/private-identifier")
    line = capsys.readouterr().out.strip()
    assert "\n" not in line and "HTTP 404" in line and "private-identifier" not in line
    assert res.headers["x-trace-id"] in line
    monkeypatch.setenv("LOG_LEVEL", "ERROR")
    client.get("/api/features")
    assert not capsys.readouterr().out
