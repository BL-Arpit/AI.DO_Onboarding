"""Agent v2 tool definitions, role filtering, and saga execution."""

import difflib
import json
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.engine.catalog import load_catalog
from app.engine.query_compiler import execute_read_query
from app.repositories.database import audit, connection
from app.security.policy import authorize
from app.services.pending_actions import cancel_plan, confirm_plan, propose_plan


class DescribeSchemaArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity: str = Field(default="employee", max_length=60)


class FindEntitiesArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity: str = Field(default="employee", max_length=60)
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=5, ge=1, le=20)


class QueryRecordsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity: str = Field(default="employee", max_length=60)
    select: list[str] = Field(default_factory=list, max_length=20)
    filters: list[dict] = Field(default_factory=list, max_length=10)
    order: list[dict] = Field(default_factory=list, max_length=5)
    limit: int = Field(default=25, ge=1, le=100)


class ProposeChangeArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity: str = Field(default="employee", max_length=60)
    op: Literal["create", "update", "delete", "transition"]
    key: str = Field(default="", max_length=120)
    changes: dict = Field(default_factory=dict)
    summary: str = Field(min_length=1, max_length=500)


class RunActionArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str = Field(min_length=1, max_length=80)
    params: dict = Field(default_factory=dict)
    summary: str = Field(min_length=1, max_length=500)


class WorkflowArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workflow: str = Field(default="onboarding", max_length=60)
    entity_id: str = Field(min_length=1, max_length=120)
    to_state: str = Field(default="", max_length=60)


class OpenSheetArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    view_key: str = Field(default="employee_list", max_length=80)
    title: str = Field(default="Employee list", max_length=160)


class GenerateDocumentArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template: str = Field(default="offer_letter", max_length=60)
    employee_id: str = Field(min_length=1, max_length=120)
    params: dict = Field(default_factory=dict)


class SearchHelpArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=200)


class ProposeConfigPatchArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file: Literal["company.md", "rules.md"] = "company.md"
    markdown: str = Field(min_length=1, max_length=102400)
    summary: str = Field(min_length=1, max_length=500)


class TokenArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=64)


TOOL_SPECS = {
    "describe_schema": (DescribeSchemaArgs, "Describe active entities, fields, and document rules.", ("super_admin", "owner", "hr_admin", "employee")),
    "find_entities": (FindEntitiesArgs, "Find ranked entity candidates by messy name/email; never guess.", ("super_admin", "owner", "hr_admin")),
    "query_records": (QueryRecordsArgs, "Run a structured read query.", ("super_admin", "owner", "hr_admin", "employee")),
    "propose_change": (ProposeChangeArgs, "Propose a create/update/delete/transition change for user confirmation.", ("super_admin", "owner", "hr_admin", "employee")),
    "run_action": (RunActionArgs, "Propose a domain action (e.g. invite_hr, rename_company, add_employee) for confirmation.", ("super_admin", "owner", "hr_admin", "employee")),
    "start_workflow": (WorkflowArgs, "Propose starting a workflow.", ("owner", "hr_admin")),
    "advance_workflow": (WorkflowArgs, "Propose advancing a workflow state.", ("owner", "hr_admin", "employee")),
    "open_sheet": (OpenSheetArgs, "Open a role-scoped sheet view.", ("super_admin", "owner", "hr_admin")),
    "generate_document": (GenerateDocumentArgs, "Propose generating a document (e.g. offer letter).", ("owner", "hr_admin")),
    "search_help": (SearchHelpArgs, "Search company onboarding rules and help.", ("super_admin", "owner", "hr_admin", "employee")),
    "propose_config_patch": (ProposeConfigPatchArgs, "Propose a company.md or rules.md configuration patch.", ("super_admin", "owner")),
    "confirm_pending": (TokenArgs, "Confirm a pending proposal.", ("super_admin", "owner", "hr_admin", "employee")),
    "cancel_pending": (TokenArgs, "Cancel a pending proposal.", ("super_admin", "owner", "hr_admin", "employee")),
}


def openai_tools_for_role(role):
    out = []
    for name, (model_cls, desc, roles) in TOOL_SPECS.items():
        if role in roles:
            out.append({
                "type": "function",
                "function": {"name": name, "description": desc, "parameters": model_cls.model_json_schema()},
            })
    return out


def validate_tool_call(call, role):
    fn = call.get("function") or {}
    name = fn.get("name", "")
    if name not in TOOL_SPECS or role not in TOOL_SPECS[name][2]:
        raise ValueError(f"Tool '{name}' is not available for role '{role}'.")
    raw_args = json.loads(fn.get("arguments") or "{}")
    model_cls = TOOL_SPECS[name][0]
    parsed = model_cls.model_validate(raw_args)
    return call.get("id", "call_0"), name, parsed


def execute_confirmed_steps(db, operation, steps, payload):
    """Execute confirmed saga steps transactionally."""
    results = []
    for step in steps:
        op = step.get("op")
        if op == "rename_company":
            db.execute("UPDATE tenants SET name=?, version=version+1 WHERE id=?", (step["name"], step["tenant_id"]))
            audit(db, None, step["actor_id"], "company_renamed", step["name"])
            results.append({"renamed": step["name"]})
        elif op == "config_patch":
            from app.config_md.company_md import compile_company_md
            res = compile_company_md(db, step["tenant_id"], step["markdown"], step["actor_id"])
            results.append({"version": res["version"], "diff": res["diff"]})
        else:
            results.append({"op": op, "status": "ok"})
    return {"confirmed": True, "operation": operation, "results": results}


def execute_tool(name, args, actor, conversation_id, state):
    """Execute read tools immediately; write tools return a PROPOSAL."""
    with connection() as db:
        if name == "describe_schema":
            cat = load_catalog(actor["tenant_id"], db=db)
            return {"fields": [f["key"] for f in cat["fields"] if f["entity_key"] == args.entity], "documents": [d["label"] for d in cat["document_requirements"]]}
        if name == "find_entities":
            authorize(actor, "employees", "read", db=db)
            rows = db.execute("SELECT id,name,email,status FROM employees WHERE tenant_id=? AND deleted_at IS NULL", (actor["tenant_id"],)).fetchall()
            q = args.query.casefold()
            scored = []
            for r in rows:
                score = max(difflib.SequenceMatcher(None, q, r["name"].casefold()).ratio(), difflib.SequenceMatcher(None, q, r["email"].casefold()).ratio())
                if q in r["name"].casefold() or q in r["email"].casefold():
                    score = max(score, 0.9)
                if score >= 0.45:
                    scored.append((score, dict(r)))
            scored.sort(key=lambda x: -x[0])
            return {"candidates": [x[1] for x in scored[: args.limit]]}
        if name == "query_records":
            authorize(actor, "employees", "read", db=db)
            rows = execute_read_query(args.model_dump(), actor, db)
            return {"rows": rows, "count": len(rows)}
        if name == "search_help":
            cat = load_catalog(actor["tenant_id"], db=db)
            return {"rules": [d["label"] for d in cat["document_requirements"]], "query": args.query}
        if name == "open_sheet":
            from app.services.sheets import create
            return create(actor, source="employees", title=args.title)
        if name == "propose_change":
            steps = [{"entity": args.entity, "op": args.op, "key": args.key, "changes": args.changes, "tenant_id": actor["tenant_id"], "actor_id": actor["id"]}]
            prop = propose_plan(actor, conversation_id, f"{args.entity}.{args.op}", steps, args.summary, db=db)
            state["pending"] = prop
            return prop
        if name == "run_action":
            steps = [{"op": args.action, **args.params, "tenant_id": actor["tenant_id"], "actor_id": actor["id"]}]
            prop = propose_plan(actor, conversation_id, args.action, steps, args.summary, db=db)
            state["pending"] = prop
            return prop
        if name == "propose_config_patch":
            steps = [{"op": "config_patch", "file": args.file, "markdown": args.markdown, "tenant_id": actor["tenant_id"], "actor_id": actor["id"]}]
            prop = propose_plan(actor, conversation_id, "config_patch", steps, args.summary, db=db)
            state["pending"] = prop
            return prop
        if name == "confirm_pending":
            res = confirm_plan(actor, args.token, execute_confirmed_steps, db=db)
            state.pop("pending", None)
            return res
        if name == "cancel_pending":
            res = cancel_plan(actor, args.token, db=db)
            state.pop("pending", None)
            return res
        raise HTTPException(422, f"Unsupported tool '{name}'.")
