"""Assemble an in-process LangGraph workflow for an authenticated turn."""

import json
import os
import time
from pathlib import Path

import httpx

from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[1]


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str | None = None
    request: str = Field(min_length=1, max_length=6000)
    context: dict
    history: list[dict] = Field(default_factory=list, max_length=20)


from providers import model_connection, timeout_seconds
from workflow import run_graph
from context_builder import build_messages, select_tools
from telemetry import measure


@measure
def run(turn, dispatch, transport=None, *, metrics):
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
    with httpx.Client(
        transport=transport,
        timeout=turn_timeout,
        trust_env=os.getenv("LLM_TRUST_ENV", "1") != "0",
    ) as client:
        functions = select_tools(
            turn.request, json.loads((ROOT / "config/tools.json").read_text())
        )
        if "sheet_review" in turn.context:
            functions = []
        return run_graph(
            messages,
            functions,
            settings,
            connection,
            client,
            dispatch,
            deadline,
            request_timeout,
            metrics,
        )
