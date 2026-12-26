"""Limit conversational context and select tools for simple reads."""

from aido.intelligence.prompts import PROMPTS
import json, re


EMPLOYEE_LIST = re.compile(
    r"(?:(?:please|can you|could you) )?(?:(?:show|open|reopen|list|view|display|give)(?: me)? )?"
    r"(?:all )?(?:the |our |my )?(?:list of )?(?:all )?employees?"
    r"(?: (?:master sheet|table|sheet|list|directory|records))?(?: again)?"
)

GREETING = re.compile(r"hi|hello|hey|good morning|good afternoon|good evening")


DIRECT_PATTERNS = {
    "reopen_panel": r"(?:(?:please|can you) )?(?:show|open|bring up|reopen)(?: me)? (?:it|that|(?:the |that |my )?(?:drawer|preview|table|sheet|spreadsheet|panel))(?: again)?",
    "open_employee_table": EMPLOYEE_LIST.pattern,
    "get_current_user": r"who am i|my account details",
    "list_accounts": r"(?:show|list) (?:all )?(?:accounts|admins|approvers)",
    "list_deliveries": r"(?:show|list) (?:all )?deliveries",
}


def direct_intent(request: str) -> str | None:
    """Match only a complete request, never an incidental phrase."""
    text = " ".join(request.lower().split()).rstrip("?.!")
    return next((name for name, pattern in DIRECT_PATTERNS.items() if re.fullmatch(pattern, text)), None)


def select_tools(request, tools):
    """Narrow available tools for recognized reads and omit tools for simple greetings."""
    if GREETING.fullmatch(request.strip().lower().rstrip("?.!")):
        return []
    intent = direct_intent(request)
    return [tool for tool in tools if tool["function"]["name"] == intent] or tools


def build_messages(turn, settings, functions=None):
    """Build bounded model messages while keeping prior user input separate from trusted instructions."""
    names = {t["function"]["name"] for t in functions or []}
    if names in ({"open_employee_table"}, {"reopen_panel"}):
        # Only sent after the server has authorized the requested panel.
        return [
            {"role": "system", "content": PROMPTS["panel"]},
            {"role": "user", "content": turn.request},
        ]
    if names == {"get_current_user"} and turn.context.get("user"):
        return [
            {"role": "system", "content": PROMPTS["identity"]},
            {"role": "user", "content": json.dumps({"request": turn.request,
             "profile": {k: turn.context["user"].get(k) for k in ("name", "role")}}, ensure_ascii=False)},
        ]
    if functions == [] and not turn.action and not turn.context.get("sheet_review") and GREETING.fullmatch(
        turn.request.strip().lower().rstrip("?.!")
    ):
        return [{"role": "system", "content": PROMPTS["greeting"]},
                {"role": "user", "content": turn.request}]
    recent = min(4, max(1, settings["history_turns"]))
    previous = turn.history[:-recent]
    # Earlier user text remains user data. Never promote it into system instructions.
    excerpts = [
        str(m.get("content", ""))[:100] for m in previous if m.get("role") == "user"
    ][-3:]
    context = dict(turn.context)
    operations = context.pop("operation_ids", [])
    if operations and "discover" in names:
        for tool in functions:
            fn = tool["function"]
            if fn["name"] == "discover":
                fn["description"] = PROMPTS["discover_override"]
                fn["parameters"]["properties"]["operation"]["enum"] = operations
    if excerpts:
        context["earlier_request_excerpts"] = excerpts
    return [
        {"role": "system", "content": PROMPTS["workspace"]},
        *[
            {
                "role": m["role"],
                "content": str(m["content"])[: min(800, settings["history_chars"])],
            }
            for m in turn.history[-recent:]
            if m.get("role") in ("user", "assistant")
        ],
        {
            "role": "user",
            "content": json.dumps({"request": turn.request, "context": context}, ensure_ascii=False, separators=(",", ":")),
        },
    ]
