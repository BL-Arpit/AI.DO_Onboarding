"""Assemble an in-process LangGraph workflow for an authenticated turn."""

import json, threading, functools
from fastapi import HTTPException
import os
import time
from pathlib import Path

import httpx

from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[1]


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str | None = None
    provider: str | None = None
    request: str = Field(min_length=1, max_length=6000)
    context: dict
    history: list[dict] = Field(default_factory=list, max_length=20)


from providers import model_connection, timeout_seconds
from workflow import run_graph
from context_builder import build_messages, select_tools
from telemetry import measure

slots = threading.BoundedSemaphore(max(1, int(os.getenv("MODEL_CONCURRENCY", "4"))))


def bounded(fn):
    @functools.wraps(fn)
    def handle(*args, **kwargs):
        if not slots.acquire(timeout=1):
            raise HTTPException(503, "Model busy. Please retry shortly.")
        try:
            return fn(*args, **kwargs)
        finally:
            slots.release()

    return handle


@bounded
@measure
def run(turn, dispatch, transport=None, *, metrics):
    settings = json.loads((ROOT / "config/runtime.json").read_text())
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
        tools = json.loads((ROOT / "config/tools.json").read_text())
        functions = select_tools(turn.request, tools)
        catalog = turn.context.get("service_tables")
        if catalog and functions == tools:
            from schema_agent import query_tool
            functions.append(query_tool(catalog))
        routes = {
            "accounts": {"list_accounts"},
            "hr_list": {"list_accounts"},
            "requests": {"query_records", "open_view"},
            "submissions": {"query_records", "open_view"},
        }
        if turn.action in routes:
            functions = [
                t for t in tools if t["function"]["name"] in routes[turn.action]
            ]
        if "sheet_review" in turn.context:
            functions = []
        messages = build_messages(turn, settings, ROOT, functions)
        panel = None
        if len(functions) == 1:
            name = functions[0]["function"]["name"]
            if name == "get_current_user" and turn.context.get("user"):
                functions = []
            elif name in {"open_employee_table", "reopen_panel"}:
                metrics["tools"] += 1
                result = dispatch(name, {})
                panel = result.get("ui")
                if not panel:
                    return dict(answer=result.get("error") or "Panel unavailable.",
                                cards=[], usage=0, error_code="panel_unavailable")
                functions = []
                settings = {**settings, "output_tokens": min(96, settings["output_tokens"])}
        response = run_graph(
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
        if panel:
            response["cards"] = [panel]
        return response
