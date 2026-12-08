"""Bounded Agent v2 tool loop with per-turn trace persistence."""

import json
import secrets
import time

from app.agent.llm_client import LLMClient
from app.agent.tools import execute_tool, openai_tools_for_role, validate_tool_call
from app.engine.catalog import load_catalog
from app.repositories.database import connection

SYSTEM_PROMPT = """You are AI.DO, an HR onboarding assistant.
Use the provided tools to read catalog/records or propose changes.
Never invent records, IDs, emails, or permissions.
Reads execute immediately; writes only return proposals for user confirmation.
If a reference is ambiguous or required values are missing, ask one focused question.
Keep replies concise and grounded in tool results."""


def run_agent_v2(thread, state, turn, user, *, client=None, max_steps=5):
    """Execute bounded LLM tool loop and store an agent_traces row."""
    llm = client or LLMClient()
    tools = openai_tools_for_role(user["role"])
    with connection() as db:
        cat = load_catalog(user["tenant_id"], db=db)

    context = {
        "actor": {"id": user["id"], "role": user["role"], "tenant_id": user["tenant_id"]},
        "fields": [f["key"] for f in cat["fields"] if f["entity_key"] == "employee"],
        "pending": state.get("pending"),
    }
    history = [
        {"role": m["role"], "content": m["text"][:600]}
        for m in thread.get("messages", [])[-6:]
        if m.get("role") in ("user", "assistant") and m.get("text")
    ]
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        *history,
        {"role": "user", "content": f"Context: {json.dumps(context)}\nRequest: {turn.text}"},
    ]

    tool_calls_log = []
    last_data = None
    final_reply = ""
    for _ in range(max_steps):
        msg, validated = llm.call_with_validation(
            messages, tools, lambda c: validate_tool_call(c, user["role"])
        )
        if not validated:
            final_reply = (msg.get("content") or "").strip() or "How can I help?"
            break
        messages.append(msg)
        for call_id, name, args in validated:
            result = execute_tool(name, args, user, thread.get("id", "default"), state)
            tool_calls_log.append({"tool": name, "args": args.model_dump(), "result": result})
            if isinstance(result, dict) and result.get("type") == "confirmation":
                last_data = result
                final_reply = result["summary"]
            messages.append({"role": "tool", "tool_call_id": call_id, "content": json.dumps(result, default=str)})
        if last_data is not None:
            break
    else:
        final_reply = "I reached the step limit for this request. Please narrow it down."

    with connection() as db:
        db.execute(
            "INSERT INTO agent_traces(id,tenant_id,user_id,conversation_id,messages_json,tool_calls_json,plan_hash,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (
                secrets.token_hex(12),
                user["tenant_id"],
                user["id"],
                thread.get("id", "default"),
                json.dumps([{"role": m.get("role"), "content": str(m.get("content", ""))[:500]} for m in messages]),
                json.dumps(tool_calls_log, default=str),
                (last_data or {}).get("plan_hash", ""),
                time.time(),
            ),
        )
    return final_reply, last_data
