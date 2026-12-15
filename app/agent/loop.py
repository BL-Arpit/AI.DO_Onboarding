"""Python agent pipeline: context → model → validated tool → model → result."""

import json
import time

from fastapi import HTTPException
from jsonschema import Draft202012Validator
from jsonschema import ValidationError as SchemaError

from app.agent.client import OUTAGE, Budget, LLMClient, ModelUnavailable
from app.agent.context import prepare
from app.agent.settings import prompt, runtime
from app.agent.tools import SCHEMAS, functions, invoke
from app.agent.trace import save
from app.engine.storage import encode


def bounded_result(result, limit):
    text = encode(result)
    return (
        text
        if len(text) <= limit
        else encode({"error": "Result too large. Narrow the query or open a sheet."})
    )


def run(thread, state, text, actor, client=None):
    settings = runtime()
    budget = Budget()
    trace = {"messages": [], "tools": [], "plans": []}
    result_card = None
    context = prepare(thread, state, actor, trace)
    start = max(0, state.get("agent_history_start", 0) - thread.get("offset", 0))
    history = [
        {"role": m["role"], "content": m["text"][: settings.history_message_chars]}
        for m in thread.get("messages", [])[start:][-settings.history_messages :]
        if m.get("role") in {"user", "assistant"}
        and (m.get("data") or {}).get("type") != "provider_blocked"
    ]
    messages = [
        {"role": "system", "content": prompt()},
        *history,
        {"role": "user", "content": encode({"context": context, "request": text})},
    ]
    repairs = 0
    try:
        client = client or LLMClient()
        rounds = 0
        while True:
            if rounds >= settings.max_steps or time.monotonic() >= budget.deadline:
                raise ModelUnavailable()
            rounds += 1
            message = client.complete(messages, functions() if result_card is None else [], budget)
            calls = message.get("tool_calls", [])
            if not calls:
                answer = message.get("content")
                if not isinstance(answer, str) or not answer.strip():
                    raise ModelUnavailable()
                return answer.strip(), result_card
            if result_card is not None or len(calls) != 1:
                raise ModelUnavailable()
            call = calls[0]
            messages.append({**message, "role": "assistant"})
            try:
                if call.get("type") != "function" or not isinstance(call.get("id"), str):
                    raise ValueError("One identified function call is required")
                name = call["function"]["name"]
                if name not in SCHEMAS:
                    raise ValueError("Unknown tool")
                arguments = json.loads(call["function"]["arguments"])
                Draft202012Validator(SCHEMAS[name]).validate(arguments)
                before = dict(state)
                try:
                    result, result_card = invoke(name, arguments, actor, state, thread)
                except Exception:
                    state.clear()
                    state.update(before)
                    raise
                trace["tools"].append({"name": name, "arguments": arguments, "result": result})
                if result_card and result_card.get("plan_hash"):
                    trace["plans"].append(result_card["plan_hash"])
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": bounded_result(result, settings.tool_result_chars),
                    }
                )
            except (HTTPException, ValueError, KeyError, TypeError, SchemaError) as exc:
                error = getattr(exc, "detail", str(exc))
                trace["tools"].append({"error": error})
                if repairs >= settings.repair_attempts:
                    raise ModelUnavailable()
                repairs += 1
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.get("id", "invalid"),
                        "content": encode(
                            {
                                "validation_error": error,
                                "repair_attempts_remaining": settings.repair_attempts - repairs,
                            }
                        ),
                    }
                )
    except ModelUnavailable:
        return OUTAGE, result_card or {
            "type": "provider_blocked",
            "status": "blocked",
            "retry_after": str(settings.retry_after_seconds),
        }
    finally:
        save(thread, state, actor, context, trace, messages, budget)
