"""Assemble an in-process LangGraph workflow for an authenticated turn."""

import threading, functools
from fastapi import HTTPException
import os
import time
from aido.storage.database import RUNTIME

import httpx

from pydantic import BaseModel, ConfigDict, Field

MAX_MESSAGE_LENGTH = 6000


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str | None = None
    provider: str | None = None
    request: str = Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)
    context: dict
    history: list[dict] = Field(default_factory=list, max_length=20)


from aido.intelligence.providers import model_connection, timeout_seconds
from aido.workflows.workflow import run_graph
from aido.intelligence.prompts import model_tools
from aido.intelligence.context_builder import build_messages, select_tools
from aido.observability.telemetry import measure

slots = threading.BoundedSemaphore(max(1, int(os.getenv("MODEL_CONCURRENCY", "4"))))


def bounded(fn):
    """Wrap workflow execution with the process-wide concurrency limit."""
    @functools.wraps(fn)
    def handle(*args, **kwargs):
        """Acquire a model slot and release it even when inference raises."""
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
    """Invoke the shared graph with a fresh HTTP client and per-turn limits."""
    settings = RUNTIME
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
        tools = model_tools()
        functions = select_tools(turn.request, tools)
        catalog = turn.context.get("service_tables")
        if catalog and functions == tools:
            from aido.company.schema_agent import query_tool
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
        messages = build_messages(turn, settings, functions)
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
