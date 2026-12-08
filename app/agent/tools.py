"""Generic tool contracts: write-shaped tools always return engine proposals."""

import json
from difflib import SequenceMatcher

from fastapi import HTTPException

from app.engine import actions, catalog, configuration
from app.engine.query import Query, query
from app.repositories.database import connection


def object_schema(properties=None, required=None):
    return {
        "type": "object",
        "properties": properties or {},
        "required": required or [],
        "additionalProperties": False,
    }


TEXT = {"type": "string", "maxLength": 1000}
ACTION = {
    "type": "object",
    "properties": {"action": TEXT, "arguments": {"type": "object"}},
    "required": ["action", "arguments"],
    "additionalProperties": False,
}
SCHEMAS = {
    "describe_schema": object_schema(),
    "find_entities": object_schema(
        {"entity": {"type": "string", "enum": ["employees", "accounts"]}, "text": TEXT},
        ["entity", "text"],
    ),
    "query_records": Query.model_json_schema(),
    "propose_change": object_schema(
        {"steps": {"type": "array", "items": ACTION, "minItems": 1, "maxItems": 12}}, ["steps"]
    ),
    "run_action": object_schema(
        {"action": TEXT, "arguments": {"type": "object"}}, ["action", "arguments"]
    ),
    "start_workflow": object_schema(
        {"record_id": TEXT, "workflow": TEXT}, ["record_id", "workflow"]
    ),
    "advance_workflow": object_schema(
        {"id": TEXT, "version": {"type": "integer", "minimum": 1}}, ["id", "version"]
    ),
    "open_sheet": object_schema({"view": TEXT}, ["view"]),
    "generate_document": object_schema(
        {"action": TEXT, "arguments": {"type": "object"}}, ["action", "arguments"]
    ),
    "search_help": object_schema({"text": TEXT}, ["text"]),
    "propose_config_patch": object_schema(
        {
            "company_md": TEXT | {"maxLength": 100000},
            "rules_md": TEXT | {"maxLength": 100000},
            "resolutions": {"type": "object"},
        },
        ["company_md", "rules_md"],
    ),
    "confirm_pending": object_schema(),
    "cancel_pending": object_schema(),
}


def functions():
    return [
        {
            "type": "function",
            "function": {"name": name, "description": name.replace("_", " "), "parameters": spec},
        }
        for name, spec in SCHEMAS.items()
    ]


def available_actions(db, actor):
    result = []
    for row in db.execute(
        "SELECT spec FROM meta_actions WHERE tenant_id=? AND enabled=1 ORDER BY id",
        (actor["tenant_id"],),
    ):
        spec = json.loads(row["spec"])
        from app.engine.policy import authorize

        try:
            authorize(db, actor, spec["resource"], spec["permission"])
        except HTTPException:
            continue
        result.append(spec)
    return result


def invoke(name, arguments, actor, state, thread):
    if name in {"confirm_pending", "cancel_pending"}:
        pending = state.get("agent_pending")
        if not pending:
            raise HTTPException(409, "There is no current pending plan.")
        result = (
            actions.confirm(actor, pending["token"])
            if name == "confirm_pending"
            else actions.cancel(actor, pending["token"])
        )
        state.pop("agent_pending", None)
        state["agent_history_start"] = thread.get("offset", 0) + len(thread.get("messages", [])) + 2
        return result, {"type": "action_result", **result}
    if name in {
        "propose_change",
        "run_action",
        "generate_document",
        "start_workflow",
        "advance_workflow",
    }:
        steps = arguments.get("steps")
        if name in {"run_action", "generate_document"}:
            steps = [arguments]
        if name == "start_workflow":
            steps = [{"action": "workflow.start", "arguments": arguments}]
        if name == "advance_workflow":
            steps = [{"action": "workflow.advance", "arguments": arguments}]
        proposal = actions.propose(actor, steps, thread.get("_id", ""))
        state["agent_pending"] = proposal
        return proposal, {"type": "action_proposal", **proposal}
    with connection() as db:
        catalog.current(db, actor["tenant_id"])
        if name == "describe_schema":
            return catalog.describe(db, actor), None
        if name == "query_records":
            return query(db, actor, arguments), None
        if name == "find_entities":
            result = query(
                db,
                actor,
                {"entity": arguments["entity"], "select": ["id", "name", "email"], "limit": 1000},
            )
            term = arguments["text"].casefold()
            candidates = []
            for row in result["rows"]:
                score = max(
                    SequenceMatcher(None, term, str(row.get(key, "")).casefold()).ratio()
                    for key in ("name", "email")
                )
                if score >= 0.35 or any(term in str(value).casefold() for value in row.values()):
                    candidates.append({**row, "score": round(score, 3)})
            candidates.sort(key=lambda r: r["score"], reverse=True)
            return {
                "candidates": candidates[:10],
                "selection_required": len(candidates) != 1
                or (candidates and candidates[0]["score"] < 0.98),
            }, None
        if name == "search_help":
            from app.engine.policy import authorize

            authorize(db, actor, "help", "read")
            return {
                "actions": available_actions(db, actor),
                "schema": catalog.describe(db, actor),
            }, None
        if name == "propose_config_patch":
            preview = configuration.preview(
                db,
                actor,
                arguments["company_md"],
                arguments["rules_md"],
                arguments.get("resolutions"),
            )
            if preview["errors"] or preview["compiled"]["questions"]:
                return preview, None
            args = {**arguments, "expected_version": preview["expected_version"]}
        elif name == "open_sheet":
            from app.engine.views import open_view

            opened = open_view(db, actor, arguments["view"])
            return opened, {
                "type": "catalog_sheet",
                "view": arguments["view"],
                "id": opened["id"],
                "title": opened["title"],
            }
        else:
            raise HTTPException(422, "Unknown tool.")
    proposal = actions.propose(
        actor, [{"action": "configuration.publish", "arguments": args}], thread.get("_id", "")
    )
    state["agent_pending"] = proposal
    return proposal, {"type": "action_proposal", **proposal}
