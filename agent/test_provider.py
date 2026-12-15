import json
import os
from unittest.mock import patch
import httpx
from pipeline import Turn, run

def invoke(respond):
    with patch.dict(os.environ, {"SERVICE_SECRET": "s" * 40, "GROQ_API_KEY": "synthetic-private-key", "GROQ_MODEL": "qwen/qwen3.8-27b", "LLM_BASE_URL":"https://api.groq.com/openai/v1", "LLM_MODEL":"", "LLM_API_KEY":"", "GROQ_REASONING_EFFORT":"", "LLM_REASONING_EFFORT":""}):
        return run(Turn(capability="opaque", request="who am i?", context={"user":{"name":"Synthetic Person","role":"employee"}}), httpx.MockTransport(respond))

def test_qwen_uses_configured_instruct_mode_and_authenticated_context():
    def respond(req):
        if req.url.path == "/internal/schema":return httpx.Response(200,json={"tools":[]})
        payload=json.loads(req.content)
        assert payload["model"] == "qwen/qwen3.8-27b"
        assert payload["reasoning_effort"] == "none"
        assert "Synthetic Person" in payload["messages"][-1]["content"]
        assert "synthetic-private-key" not in json.dumps(payload)
        return httpx.Response(200,json={"choices":[{"message":{"content":"You are Synthetic Person."}}]})
    assert invoke(respond)["answer"] == "You are Synthetic Person."

def test_rate_limits_report_the_real_category_without_credentials():
    def respond(req):
        if req.url.path == "/internal/schema":return httpx.Response(200,json={"tools":[]})
        return httpx.Response(429,json={"error":{"message":"private content must not be echoed"}})
    result=invoke(respond)
    assert result["error_code"] == "model_rate_limit"
    assert "private content" not in json.dumps(result)

def test_reasoning_output_exhaustion_is_not_reported_as_network_failure():
    def respond(req):
        if req.url.path == "/internal/schema":return httpx.Response(200,json={"tools":[]})
        return httpx.Response(200,json={"choices":[{"finish_reason":"length","message":{"content":"","reasoning":"hidden thoughts"}}]})
    result=invoke(respond)
    assert result["error_code"] == "model_output_limit"
    assert "hidden thoughts" not in json.dumps(result)

def test_model_auth_failure_is_specific():
    def respond(req):
        if req.url.path == "/internal/schema":return httpx.Response(200,json={"tools":[]})
        return httpx.Response(401,json={"error":{"message":"Do not echo response bodies"}})
    assert invoke(respond)["error_code"] == "model_auth"
