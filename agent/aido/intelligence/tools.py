"""Serve authorized read tools and prepare proposals. No tool can approve a change."""

from aido.observability import telemetry as obs


import os
from aido.company import company_tables
from sqlalchemy import select
from fastapi import HTTPException
from aido.intelligence.prompts import model_tools
from aido.storage.database import log, RUNTIME, jobs, require, rows, rules, scoped
from aido.workflows.operations import permitted, propose
from aido.storage.repository import Repository
from aido.identity.auth import public
from aido.identity.policy import grant


def providers():
    """Build the selectable model provider list and choose a configured default."""
    profiles = RUNTIME["providers"]
    enabled = {
        "ollama": os.getenv("OLLAMA_BASE_URL"),
        "groq": os.getenv("LLM_API_KEY") or os.getenv("GROQ_API_KEY"),
    }
    options = [
        dict(id=k, label=p["label"]) for k, p in profiles.items() if enabled.get(k)
    ]
    preferred = os.getenv("LLM_PROVIDER")
    return dict(
        options=options,
        default=(
            preferred
            if enabled.get(preferred)
            else options[0]["id"] if options else None
        ),
    )


def catalog(repo, *, options=None):
    """Return authorized operations, readable entities and role-appropriate company settings."""
    return {
        **{
            k: v
            for k, v in repo.cfg.items()
            if k != "service_tables" and (repo.a["role"] != "employee"
            or k not in {"access", "templates", "workflows"})
        },
        "service_tables": company_tables.catalog(repo),
        "revision": repo.revision,
        "model_providers": options if options is not None else providers(),
        "operations": [
            dict(id=k, label=v["label"])
            for k, v in rules["operations"].items()
            if permitted(repo, k)
        ],
        "entities": [
            dict(id=k, label=v["label"])
            for k, v in rules["entities"].items()
            if repo.a["role"] in v["read"]
        ],
    }


def table_result(name, data):
    """Pair structured rows with the table card expected by the frontend."""
    return dict(rows=data, ui=dict(type="runtime_table", title=name, rows=data))


@obs.traced("tool.dispatch")
def call(db, c, a, name, b):
    """Dispatch an authorized read or prepare a proposal for a separate human decision."""
    obs.annotate(tool=name if name in TOOL_NAMES else "unknown")
    repo = Repository(db, c, a)
    if name == "open_employee_table":
        repo.query("employees", limit=1)
        return dict(panel="employees", read_only=True, ui={"type": "employee_panel"})
    if name == "get_current_user":
        return public(a)
    if name == "discover":
        k = b.get("operation")
        if not k:
            return catalog(repo)
        require(permitted(repo, k))
        op = rules["operations"][k]
        return dict(id=k, label=op["label"], schema=op["schema"])
    if name in ("propose_operation", "propose_plan"):
        return (
            propose(db, c, a, "plan.execute", b)
            if name == "propose_plan"
            else propose(db, c, a, b["operation"], b["input"])
        )
    if name == "get_record":
        r = repo.get(b["entity"], b["id"])
        return dict(record=r, ui=dict(type="runtime_record", record=r))
    if name == "query_company_table":
        data = company_tables.query(repo, b)
        log(c,a,"company.table.read",{"table": b["table"], "rows": len(data)})
        result = table_result(b["table"],data)
        # Show data only in the UI. No records are sent back to the model.
        result.pop("rows")
        result["displayed"] = len(data)
        return result
    if name == "query_records":
        entity = b["entity"]
        records = repo.query(
            entity, b.get("where"), b.get("archived", False), b.get("limit", 20)
        )
        result = table_result(entity, records)
        if entity == "employees":
            keys = {"id", "name", "status", "version", "employment_status"}
            result["rows"] = [
                {k: v for k, v in row.items() if k in keys} for row in records
            ]
        return result
    if name == "open_view":
        view = next((v for v in repo.cfg["views"] if v["id"] == b["view"]), None)
        require(view)
        data = repo.query(view["entity"], view.get("where"))
        return table_result(
            view["label"], [{k: r.get(k) for k in view["columns"]} for r in data]
        )
    if name == "search_context":
        text = b["text"].casefold()
        return dict(
            matches=[
                {k: r.get(k) for k in ("entity", "id", "name", "status")}
                for spec in catalog(repo)["entities"]
                for r in repo.query(spec["id"])
                if text in str(r.get("name", "")).casefold()
            ][:20]
        )
    if name == "list_accounts":
        t = db.users
        roles = set(rules["account_reads"].get(a["role"], []))
        require(roles)
        if b.get("group"):
            roles &= set(rules["account_groups"][b["group"]]["roles"])
        if b.get("roles"):
            roles &= set(b["roles"])
        q = select(t.c.id, t.c.name, t.c.email, t.c.role, t.c.disabled).where(
            t.c[db.tenant] == a["tenant"], t.c.role.in_(roles)
        )
        if not b.get("include_disabled"):
            q = q.where(t.c.disabled == 0)
        return table_result(
            "Accounts",
            [
                u
                for u in rows(c, q.limit(100))
                if grant(db, c, a, "accounts", "read", u["id"], u["role"])
            ],
        )
    if name == "list_deliveries":
        return table_result(
            "Deliveries",
            rows(
                c,
                select(jobs.c.id, jobs.c.status, jobs.c.created)
                .where(scoped(jobs, a))
                .order_by(jobs.c.created.desc())
                .limit(50),
            ),
        )
    if name == "read_file":
        f = repo.blob(b["id"])
        log(c, a, "file.read", {"id": f.id})
        i = b.get("offset", 0)
        if f.mime == "application/vnd.ms-excel":
            import json

            data = json.loads(f.text)
            sample = []
            for row in data[i : i + 15]:
                if len(json.dumps(sample + [row])) > 3600:
                    break
                sample.append(row)
            return dict(
                id=f.id,
                rows=sample,
                total_rows=len(data),
                offset=i,
                more=i + len(sample) < len(data),
                offset_unit="rows",
            )
        return dict(
            id=f.id,
            filename=f.filename,
            text=f.text[i : i + min(b.get("limit", 8000), 12000)],
            total=len(f.text),
        )
    raise HTTPException(422, "Unknown tool.")


TOOL_NAMES = {"query_company_table"} | frozenset(t["function"]["name"] for t in model_tools())
