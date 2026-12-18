"""Verify provider isolation, payloads and failure responses."""
import json
import os
from unittest.mock import patch
import httpx
from pipeline import Turn, run


def invoke(respond):
    with patch.dict(
        os.environ,
        {
            "SERVICE_SECRET": "s" * 40,
            "GROQ_API_KEY": "synthetic-private-key",
            "GROQ_MODEL": "qwen/qwen3.8-27b",
            "LLM_BASE_URL": "https://api.groq.com/openai/v1",
            "LLM_MODEL": "",
            "LLM_API_KEY": "",
            "GROQ_REASONING_EFFORT": "",
            "LLM_REASONING_EFFORT": "",
        },
    ):
        return run(
            Turn(
                capability="opaque",
                request="who am i?",
                context={"user": {"name": "Synthetic Person", "role": "employee"}},
            ),
            httpx.MockTransport(respond),
        )


def test_qwen_uses_configured_instruct_mode_and_authenticated_context():
    def respond(req):
        if req.url.path == "/internal/schema":
            return httpx.Response(200, json={"tools": []})
        payload = json.loads(req.content)
        assert payload["model"] == "qwen/qwen3.8-27b"
        assert payload["reasoning_effort"] == "none"
        assert "Synthetic Person" in payload["messages"][-1]["content"]
        assert "synthetic-private-key" not in json.dumps(payload)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "You are Synthetic Person."}}]},
        )

    assert invoke(respond)["answer"] == "You are Synthetic Person."


def test_rate_limits_report_the_real_category_without_credentials():
    def respond(req):
        if req.url.path == "/internal/schema":
            return httpx.Response(200, json={"tools": []})
        return httpx.Response(
            429, json={"error": {"message": "private content must not be echoed"}}
        )

    result = invoke(respond)
    assert result["error_code"] == "model_rate_limit"
    assert "private content" not in json.dumps(result)


def test_reasoning_output_exhaustion_is_not_reported_as_network_failure():
    def respond(req):
        if req.url.path == "/internal/schema":
            return httpx.Response(200, json={"tools": []})
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "length",
                        "message": {"content": "", "reasoning": "hidden thoughts"},
                    }
                ]
            },
        )

    result = invoke(respond)
    assert result["error_code"] == "model_output_limit"
    assert "hidden thoughts" not in json.dumps(result)


def test_model_auth_failure_is_specific():
    def respond(req):
        if req.url.path == "/internal/schema":
            return httpx.Response(200, json={"tools": []})
        return httpx.Response(
            401, json={"error": {"message": "Do not echo response bodies"}}
        )

    assert invoke(respond)["error_code"] == "model_auth"


def test_ollama_uses_own_remote_profile_not_groq_credentials():
    seen = []

    def respond(req):
        if req.url.path == "/internal/schema":
            return httpx.Response(200, json={"tools": []})
        seen.append(req)
        payload = json.loads(req.content)
        assert payload["model"] == "qwen3.5:4b"
        assert "max_tokens" in payload and "max_completion_tokens" not in payload
        assert "parallel_tool_calls" not in payload
        assert payload["reasoning_effort"] == "none"
        assert "authorization" not in req.headers
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "Local answer."}}]}
        )

    with patch.dict(
        os.environ,
        {
            "SERVICE_SECRET": "s" * 40,
            "GROQ_API_KEY": "do-not-send-to-ollama",
            "LLM_API_KEY": "also-private",
            "OLLAMA_BASE_URL": "http://192.168.1.50:11434/v1",
            "OLLAMA_ALLOW_PRIVATE_HTTP": "1",
            "OLLAMA_MODEL": "qwen3.5:4b",
            "OLLAMA_API_KEY": "",
            "OLLAMA_REASONING_EFFORT": "",
        },
    ):
        result = run(
            Turn(capability="opaque", request="Hello", context={}, provider="ollama"),
            httpx.MockTransport(respond),
        )
    assert result["answer"] == "Local answer." and seen[0].url.host == "192.168.1.50"


def test_remote_plain_http_requires_explicit_private_opt_in():
    from pipeline import model_connection, ROOT

    settings = json.loads((ROOT / "config/runtime.json").read_text())
    for url, allowed in [
        ("http://192.168.1.50:11434/v1", "0"),
        ("http://8.8.8.8:11434/v1", "1"),
        ("http://169.254.169.254/v1", "1"),
    ]:
        with patch.dict(
            os.environ, {"OLLAMA_BASE_URL": url, "OLLAMA_ALLOW_PRIVATE_HTTP": allowed}
        ):
            try:
                model_connection("ollama", settings)
            except ValueError:
                pass
            else:
                raise AssertionError("Unapproved HTTP endpoint accepted")


def test_ollama_timeouts_distinguish_connect_from_inference():
    from pipeline import provider_failure

    request = httpx.Request("POST", "http://192.168.1.58:11434/v1/chat/completions")
    a = provider_failure(
        httpx.ConnectTimeout("connect", request=request), [], provider="ollama"
    )
    b = provider_failure(
        httpx.ReadTimeout("read", request=request), [], provider="ollama"
    )
    assert a["error_code"] == "model_connect_timeout"
    assert b["error_code"] == "model_inference_timeout"
    assert "pending changes" not in b["answer"]


def test_ollama_timeout_budget_is_configurable_and_bounded():
    from pipeline import timeout_seconds, ROOT

    profile = json.loads((ROOT / "config/runtime.json").read_text())["providers"][
        "ollama"
    ]
    with patch.dict(
        os.environ,
        {"OLLAMA_TURN_TIMEOUT_SECONDS": "300", "OLLAMA_REQUEST_TIMEOUT_SECONDS": "240"},
    ):
        assert timeout_seconds(profile, "turn_timeout_seconds", 60) == 300
        assert timeout_seconds(profile, "request_timeout_seconds", 30) == 240
    for invalid in ["0", "601", "forever", "1.5"]:
        with patch.dict(os.environ, {"OLLAMA_TURN_TIMEOUT_SECONDS": invalid}):
            try:
                timeout_seconds(profile, "turn_timeout_seconds", 60)
            except ValueError:
                pass
            else:
                raise AssertionError("Invalid budget accepted")


def test_qwen_tunnel():
    def respond(req):
        if req.url.path == "/internal/schema":
            return httpx.Response(200, json={"tools": []})
        body = json.loads(req.content)
        assert req.url.path == "/v1/chat/completions"
        assert "authorization" not in req.headers
        assert body["stream"] is False and body["model"] == "qwen2.5:7b"
        assert "reasoning_effort" not in body
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "Hello!"}}]}
        )

    with patch.dict(
        os.environ,
        dict(
            SERVICE_SECRET="s" * 40,
            OLLAMA_BASE_URL="https://example.org/v1",
            OLLAMA_MODEL="qwen2.5:7b",
            OLLAMA_API_KEY="",
        ),
    ):
        assert (
            run(
                Turn(
                    capability="opaque",
                    request="Say hello",
                    context={},
                    provider="ollama",
                ),
                httpx.MockTransport(respond),
            )["answer"]
            == "Hello!"
        )
