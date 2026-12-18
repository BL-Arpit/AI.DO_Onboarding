"""Limit conversational context and select tools for simple reads."""

import json, re


def select_tools(request, tools):
    text = request.strip().lower().rstrip("?.!")
    patterns = {
        "get_current_user": r"who am i|my account details",
        "list_accounts": r"(?:show|list) (?:all )?(?:accounts|admins|approvers)",
        "list_deliveries": r"(?:show|list) (?:all )?deliveries",
    }
    selected = [
        t
        for t in tools
        if re.fullmatch(patterns.get(t["function"]["name"], r"(?!)"), text)
    ]
    return selected or tools


def build_messages(turn, settings, root):
    recent = settings["history_turns"]
    previous = turn.history[:-recent]
    # Earlier user text remains user data. Never promote it into system instructions.
    excerpts = [
        str(m.get("content", ""))[:100] for m in previous if m.get("role") == "user"
    ][-3:]
    context = dict(turn.context)
    if excerpts:
        context["earlier_request_excerpts"] = excerpts
    return [
        {"role": "system", "content": (root / "config/agent.md").read_text()},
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
            "content": json.dumps({"request": turn.request, "context": context}),
        },
    ]
