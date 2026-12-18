"""Exercise bounded retries, telemetry privacy and context selection."""
import json, httpx
from context_builder import select_tools
from pipeline import Turn, run


def test_retry_cache_and_privacy(monkeypatch, capsys):
    for name, value in dict(
        LLM_MODEL="test",
        LLM_API_KEY="private",
        SERVICE_SECRET="x" * 40,
        TELEMETRY_ENABLED="true",
    ).items():
        monkeypatch.setenv(name, value)
    requests = []

    def respond(req):
        path = req.url.path
        requests.append(path)
        if path == "/internal/schema":
            return httpx.Response(
                200,
                json={
                    "tools": [
                        {
                            "type": "function",
                            "function": {
                                "name": "read_file",
                                "parameters": {"type": "object"},
                            },
                        }
                    ]
                },
            )
        if path == "/internal/tools":
            return httpx.Response(200, json={"text": "confidential"})
        n = requests.count(path)
        if n == 1:
            raise httpx.ConnectError("unavailable", request=req)
        msg = (
            {"content": "OK"}
            if n == 4
            else {
                "tool_calls": [
                    {
                        "id": str(n),
                        "type": "function",
                        "function": {"name": "read_file", "arguments": "{}"},
                    }
                ]
            }
        )
        return httpx.Response(
            200, json={"choices": [{"message": msg}], "usage": {"total_tokens": 10}}
        )

    outcome = run(
        Turn(provider="groq", capability="private", request="confidential", context={}),
        httpx.MockTransport(respond),
    )
    assert outcome["answer"] == "OK" and requests.count("/internal/tools") == 1
    raw = capsys.readouterr().out
    stats = json.loads(raw)
    assert stats["retries"] == stats["cache_hits"] == 1 and stats["tokens"] == 30
    assert "confidential" not in raw and "private" not in raw


def test_selection_preserves_multistep_requests():
    tools = [{"function": {"name": n}} for n in ("list_accounts", "propose_plan")]
    assert select_tools("List accounts", tools) == tools[:1]
    assert select_tools("List accounts and invite someone", tools) == tools
