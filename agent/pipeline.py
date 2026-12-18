"""Authenticate internal requests and assemble the per-turn workflow."""
import json
import logging
import os
import time
from pathlib import Path

import httpx
from fastapi import FastAPI, Header, HTTPException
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


from providers import model_connection, timeout_seconds, provider_failure
from workflow import run_graph
from context_builder import build_messages, select_tools
from telemetry import measure


@measure
def run(turn, transport=None, *, metrics):
    settings = json.loads((ROOT / "config/runtime.json").read_text())
    messages = build_messages(turn, settings, ROOT)
    connection = model_connection(turn.provider, settings)
    selected = connection[0]
    metrics["provider"] = selected or "default"
    profile = settings.get("providers", {}).get(selected, {})
    turn_timeout = timeout_seconds(
        profile, "turn_timeout_seconds", settings["timeout_seconds"]
    )
    request_timeout = timeout_seconds(profile, "request_timeout_seconds", 30)
    deadline = time.monotonic() + turn_timeout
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
        functions = select_tools(turn.request, schema.json()["tools"])
        return run_graph(
            messages,
            functions,
            settings,
            connection,
            client,
            internal,
            base,
            headers,
            deadline,
            request_timeout,
            metrics,
        )


@app.post("/run")
def execute(turn: Turn, authorization: str = Header(default="")):
    import secrets

    key = os.getenv("SERVICE_SECRET", "")
    if len(key) < 32 or not secrets.compare_digest(authorization, "Bearer " + key):
        raise HTTPException(403, "Internal service only.")
    try:
        return run(turn)
    except httpx.HTTPError as exc:
        stage = (
            "platform"
            if exc.request and exc.request.url.path.startswith("/internal/")
            else "model"
        )
        return provider_failure(exc, [], stage)
    except (
        ValueError,
        KeyError,
        IndexError,
        AttributeError,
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
