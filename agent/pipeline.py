"""Generic model/tool loop. No database, onboarding handlers, OCR or business imports."""

import json
import logging
import os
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
    request: str = Field(min_length=1, max_length=6000)
    context: dict
    history: list[dict] = Field(default_factory=list, max_length=20)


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
    cards, usage, deadline = [], 0, time.monotonic() + settings["timeout_seconds"]
    base = os.getenv("PLATFORM_INTERNAL_URL", "http://127.0.0.1:3000").rstrip("/")
    headers = {
        "Authorization": "Bearer " + os.environ["SERVICE_SECRET"],
        "X-Run-Capability": turn.capability,
    }
    with (
        httpx.Client(
            transport=transport, timeout=settings["timeout_seconds"], trust_env=False
        ) as internal,
        httpx.Client(
            transport=transport,
            timeout=settings["timeout_seconds"],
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
            model = os.getenv("LLM_MODEL") or os.getenv("GROQ_MODEL")
            key = os.getenv("LLM_API_KEY") or os.getenv("GROQ_API_KEY")
            if not model or not key:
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
            url = (
                os.getenv("LLM_BASE_URL")
                or os.getenv("GROQ_BASE_URL")
                or "https://api.groq.com/openai/v1"
            ).rstrip("/")
            if not url.startswith("https://") and not (
                (
                    settings["allow_local_http"]
                    or os.getenv("LLM_ALLOW_LOCAL_HTTP") == "1"
                )
                and url.startswith(("http://localhost:", "http://127.0.0.1:"))
            ):
                raise ValueError("Use HTTPS for remote model providers.")
            response = client.post(
                url + "/chat/completions",
                headers={"Authorization": "Bearer " + key},
                json=payload,
                timeout=max(0.1, min(30, deadline - time.monotonic())),
            )
            response.raise_for_status()
            result = response.json()
            message = result["choices"][0]["message"]
            usage += int(
                result.get("usage", {}).get(
                    "total_tokens", estimated + payload["max_completion_tokens"]
                )
            )
            calls = message.get("tool_calls") or []
            if not calls:
                if (
                    not isinstance(message.get("content"), str)
                    or not message["content"].strip()
                ):
                    raise ValueError("Empty model response.")
                return {
                    "answer": message["content"][:6000],
                    "cards": cards,
                    "usage": usage,
                }
            if len(calls) != 1 or not isinstance(calls[0].get("id"), str):
                raise ValueError("One identified tool call is required.")
            call = calls[0]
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
                cards.append(output["ui"])
            if isinstance(output, dict) and output.get("proposal"):
                return {
                    "answer": "Review the proposed change below.",
                    "cards": cards,
                    "usage": usage,
                }
            serialized = json.dumps(output)
            messages.extend(
                [
                    {
                        "role": "assistant",
                        "content": message.get("content"),
                        "tool_calls": calls,
                    },
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": serialized
                        if len(serialized) <= settings["tool_chars"]
                        else '{"error":"Narrow the query or open a view."}',
                    },
                ]
            )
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
    except (
        httpx.HTTPError,
        ValueError,
        KeyError,
        TypeError,
        SchemaError,
        ImportError,
    ) as exc:
        logging.getLogger("aido.agent").warning("Agent failure: %s", type(exc).__name__)
        return {
            "answer": "The model connection was interrupted. Check pending changes before retrying.",
            "cards": [],
            "unavailable": True,
        }


@app.get("/health")
def health():
    return {"ready": True}
