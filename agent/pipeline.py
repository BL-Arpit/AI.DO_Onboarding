"""Generic model/tool loop. No database, onboarding handlers, OCR or business imports."""

import json
import ipaddress
from urllib.parse import urlparse
import logging
import os
import re
import time
from pathlib import Path

import httpx
from fastapi import FastAPI, Header, HTTPException
from jsonschema import Draft202012Validator
from jsonschema import ValidationError as SchemaError
from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[1]
app = FastAPI(docs_url=None, redoc_url=None)


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    capability: str
    provider: str | None = None
    request: str = Field(min_length=1, max_length=6000)
    context: dict
    history: list[dict] = Field(default_factory=list, max_length=20)


def provider_failure(exc, cards, stage="model", provider=None):
    status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
    detail = {}
    if isinstance(exc, httpx.HTTPStatusError):
        try:
            error = exc.response.json().get("error", {})
            detail = {k: v for k in ("code", "type", "param") if isinstance((v := error.get(k)), str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", v)}
        except (ValueError, AttributeError):
            pass
    if isinstance(exc, httpx.TimeoutException):
        code, answer = "model_timeout", "The model request timed out. Your pending changes remain available for review."
    elif status in (401, 403):
        code, answer = "model_auth", "The model provider rejected authentication or model access. Check the configured API key and account permissions on Render."
    elif status == 429:
        code, answer = "model_rate_limit", "The model provider rate limit or quota was reached. Check the provider usage before retrying."
    elif status in (400, 404, 422):
        code, answer = "model_request_rejected", "The model provider rejected the model, endpoint or request settings. Check the model diagnostic in the server log."
    elif status and status >= 500:
        code, answer = "model_provider_unavailable", "The model provider is temporarily unavailable. Your pending changes remain available for review."
    else:
        code, answer = "model_connection", "The model provider could not be reached. Check the server network and provider endpoint."
    if provider == "ollama" and stage == "model" and isinstance(exc, httpx.TimeoutException):
        if isinstance(exc, httpx.ConnectTimeout):
            code, answer = "model_connect_timeout", "The app server could not connect to Ollama in time. Check the endpoint and network route."
        else:
            code, answer = "model_inference_timeout", "Ollama did not finish the response in time. Check the model PC and its inference speed."
    if stage == "platform":
        code, answer = "agent_tools_unavailable", "The agent could not reach its authenticated workspace tools. Check the platform and agent service connection."
    logging.getLogger("aido.agent").warning("Agent request failed: stage=%s status=%s type=%s code=%s", stage, status, type(exc).__name__, code)
    if detail:
        logging.getLogger("aido.agent").warning("Provider diagnostic: %s", json.dumps(detail))
    return {"answer": answer, "cards": cards, "unavailable": True, "error_code": code}


def model_connection(provider, settings):
    selected = provider or os.getenv("LLM_PROVIDER", "").strip()
    if selected and selected not in settings.get("providers", {}):
        raise ValueError("Unknown model provider.")
    if selected == "ollama":
        url = os.getenv("OLLAMA_BASE_URL", "").rstrip("/")
        model = os.getenv("OLLAMA_MODEL") or settings["providers"]["ollama"]["default_model"]
        if model not in settings["providers"]["ollama"]["allowed_models"]:
            raise ValueError("Local model is not enabled in the configured Qwen model list.")
        key = os.getenv("OLLAMA_API_KEY")
        effort = os.getenv("OLLAMA_REASONING_EFFORT") or settings["providers"]["ollama"].get("reasoning_effort")
        if not url:
            raise ValueError("Configure OLLAMA_BASE_URL on the server.")
    else:
        url = (os.getenv("LLM_BASE_URL") or os.getenv("GROQ_BASE_URL") or "https://api.groq.com/openai/v1").rstrip("/")
        model = os.getenv("LLM_MODEL") or os.getenv("GROQ_MODEL")
        key = os.getenv("LLM_API_KEY") or os.getenv("GROQ_API_KEY")
        effort = os.getenv("LLM_REASONING_EFFORT") or os.getenv("GROQ_REASONING_EFFORT") or settings.get("model_parameters", {}).get(model, {}).get("reasoning_effort")
    parsed = urlparse(url)
    if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Invalid configured provider URL.")
    local_http = False
    if selected == "ollama" and os.getenv("OLLAMA_ALLOW_PRIVATE_HTTP") == "1":
        try:
            ip = ipaddress.ip_address(parsed.hostname)
            local_http = any(ip in ipaddress.ip_network(net) for net in (["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "100.64.0.0/10"] if ip.version == 4 else ["::1/128", "fc00::/7"]))
        except ValueError:
            local_http = parsed.hostname == "localhost"
    loopback = parsed.hostname in ("localhost", "127.0.0.1") and (settings["allow_local_http"] or os.getenv("LLM_ALLOW_LOCAL_HTTP") == "1")
    if parsed.scheme != "https" and not (parsed.scheme == "http" and (local_http or loopback)):
        raise ValueError("Use HTTPS or explicitly allow private Ollama HTTP.")
    return selected, model, key, url, effort


def timeout_seconds(profile, key, fallback):
    name = profile.get(key.removesuffix("_seconds") + "_env")
    raw = (os.getenv(name) if name else None) or profile.get(key, fallback)
    value = int(raw)
    if str(value) != str(raw) or not 1 <= value <= 600:
        raise ValueError("Model timeout must be an integer from 1 to 600 seconds.")
    return value


def run(turn, transport=None):
    settings = json.loads((ROOT / "config/runtime.json").read_text())
    messages = [
        {"role": "system", "content": (ROOT / "config/agent.md").read_text()},
        *[
            {
                "role": m["role"],
                "content": str(m["content"])[: settings["history_chars"]],
            }
            for m in turn.history[-settings["history_turns"] :]
            if m.get("role") in ("user", "assistant")
        ],
        {
            "role": "user",
            "content": json.dumps({"request": turn.request, "context": turn.context}),
        },
    ]
    selected, model, key, url, effort = model_connection(turn.provider, settings)
    profile = settings.get("providers", {}).get(selected, {})
    turn_timeout = timeout_seconds(profile, "turn_timeout_seconds", settings["timeout_seconds"])
    request_timeout = timeout_seconds(profile, "request_timeout_seconds", 30)
    cards, usage, deadline = [], 0, time.monotonic() + turn_timeout
    base = os.getenv("PLATFORM_INTERNAL_URL", "http://127.0.0.1:3000").rstrip("/")
    headers = {
        "Authorization": "Bearer " + os.environ["SERVICE_SECRET"],
        "X-Run-Capability": turn.capability,
    }
    with (
        httpx.Client(
            transport=transport, timeout=turn_timeout, trust_env=False
        ) as internal,
        httpx.Client(
            transport=transport,
            timeout=turn_timeout,
            trust_env=os.getenv("LLM_TRUST_ENV", "1") != "0",
        ) as client,
    ):
        schema = internal.get(base + "/internal/schema", headers=headers)
        schema.raise_for_status()
        functions = schema.json()["tools"]
        schemas = {
            f["function"]["name"]: f["function"]["parameters"] for f in functions
        }
        for step in range(settings["max_steps"]):
            if time.monotonic() >= deadline:
                break
            if not model or (not key and selected != "ollama"):
                return {
                    "answer": "Configure the model provider to use chat. Workspace tools remain available.",
                    "cards": cards,
                    "usage": usage,
                }
            estimated = (
                len(json.dumps(messages).encode())
                + len(json.dumps(functions).encode())
                + 2
            ) // 3
            available = settings["max_turn_tokens"] - usage - estimated
            if available <= 0:
                break
            payload = {
                "model": model,
                "messages": messages,
                "tools": functions,
                "tool_choice": "auto",
                "parallel_tool_calls": False,
                "temperature": 0.1,
                "max_completion_tokens": min(settings["output_tokens"], available),
            }
            if selected == "ollama":
                payload["stream"] = False
                payload["max_tokens"] = payload.pop("max_completion_tokens")
                payload.pop("parallel_tool_calls", None)
            if effort and model != "qwen2.5:7b":
                payload["reasoning_effort"] = effort
            try:
                response = client.post(
                    url + "/chat/completions",
                    headers={"Authorization": "Bearer " + key} if key else {},
                    json=payload,
                    timeout=httpx.Timeout(max(0.1, min(request_timeout, deadline - time.monotonic())), connect=min(10, max(0.1, deadline-time.monotonic()))),
                )
                response.raise_for_status()
            except httpx.HTTPError as exc:
                return provider_failure(exc, cards, provider=selected)
            result = response.json()
            message = result["choices"][0]["message"]
            usage += int(
                result.get("usage", {}).get(
                    "total_tokens", estimated + payload.get("max_completion_tokens", payload.get("max_tokens", 0))
                )
            )
            calls = message.get("tool_calls") or []
            if not calls:
                if (
                    not isinstance(message.get("content"), str)
                    or not message["content"].strip()
                ):
                    limited = result["choices"][0].get("finish_reason") == "length"
                    return {"answer": "The model used its response budget before producing an answer. Check reasoning effort and output token settings." if limited else "The model returned an empty answer. Check the model configuration and retry.", "cards": cards, "unavailable": True, "error_code": "model_output_limit" if limited else "model_empty_response"}
                return {
                    "answer": message["content"][:6000],
                    "cards": cards,
                    "usage": usage,
                }
            if len(calls) > settings["max_steps"] or any(not isinstance(call.get("id"), str) for call in calls):
                raise ValueError("Invalid tool call sequence.")
            messages.append({"role": "assistant", "content": message.get("content"), "tool_calls": calls})
            for call in calls:
                try:
                    name = call["function"]["name"]
                    arguments = json.loads(call["function"]["arguments"])
                    if name not in schemas:
                        raise ValueError("Unknown tool")
                    Draft202012Validator(schemas[name]).validate(arguments)
                    tool = internal.post(
                        base + "/internal/tools",
                        headers=headers,
                        json={"name": name, "arguments": arguments},
                        timeout=max(0.1, deadline - time.monotonic()),
                    )
                    output = (
                        tool.json()
                        if tool.is_success
                        else {"error": tool.json().get("error", "Tool rejected.")}
                    )
                except (ValueError, KeyError, SchemaError) as exc:
                    output = {"error": str(exc)[:200]}
                if isinstance(output, dict) and output.get("ui"):
                    card = output["ui"]
                    empty_table = card.get("kind") == "table" and not card.get("rows")
                    if not empty_table and card not in cards:
                        cards.append(card)
                if isinstance(output, dict) and output.get("proposal"):
                    return {
                        "answer": "Review the proposed change below.",
                        "cards": cards,
                        "usage": usage,
                    }
                serialized = json.dumps(output)
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": serialized if len(serialized) <= settings["tool_chars"] else '{"error":"Narrow the query or open a view."}'})

    return {
        "answer": "The agent reached its limit. Narrow the request and try again.",
        "cards": cards,
        "usage": usage,
    }


@app.post("/run")
def execute(turn: Turn, authorization: str = Header(default="")):
    import secrets

    key = os.getenv("SERVICE_SECRET", "")
    if len(key) < 32 or not secrets.compare_digest(authorization, "Bearer " + key):
        raise HTTPException(403, "Internal service only.")
    try:
        return run(turn)
    except httpx.HTTPError as exc:
        stage = "platform" if exc.request and exc.request.url.path.startswith("/internal/") else "model"
        return provider_failure(exc, [], stage)
    except (
        ValueError,
        KeyError,
        TypeError,
        SchemaError,
        ImportError,
    ) as exc:
        logging.getLogger("aido.agent").warning("Agent failure: %s", type(exc).__name__)
        return {
            "answer": "The agent received an invalid response or configuration. Check the agent error type in the server log before retrying.",
            "error_code": "agent_response_invalid",
            "cards": [],
            "unavailable": True,
        }


@app.get("/health")
def health():
    return {"ready": True}
