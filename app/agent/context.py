"""Authenticated context adapter; company facts remain authoritative SQL data."""

import json

from fastapi import HTTPException

from app.agent.tools import available_actions
from app.engine import actions, catalog
from app.repositories.database import connection


def prepare(thread, state, actor, trace):
    with connection() as db:
        current = catalog.current(db, actor["tenant_id"])
        actions.install(db, actor["tenant_id"])
        if (
            state.get("agent_catalog_version", current["version"]) != current["version"]
            or state.get("agent_actor_role", actor["role"]) != actor["role"]
            or state.get("agent_tenant_id", actor["tenant_id"]) != actor["tenant_id"]
        ):
            state["agent_history_start"] = thread.get("offset", 0) + len(thread.get("messages", []))
            state.pop("agent_pending", None)
        state["agent_catalog_version"] = current["version"]
        state["agent_actor_role"] = actor["role"]
        state["agent_tenant_id"] = actor["tenant_id"]
        trace.update(catalog_version=current["version"], actor_role=actor["role"])
        recent_result = None
        pending = state.get("agent_pending")
        if pending:
            try:
                saved_plan = actions.pending_row(db, actor, pending["token"])
            except HTTPException:
                state.pop("agent_pending", None)
                state["agent_history_start"] = thread.get("offset", 0) + len(
                    thread.get("messages", [])
                )
            else:
                if saved_plan["status"] != "pending":
                    recent_result = (
                        json.loads(saved_plan["result"])
                        if saved_plan["result"]
                        else {"status": saved_plan["status"]}
                    )
                    state.pop("agent_pending", None)
                    state["agent_history_start"] = thread.get("offset", 0) + len(
                        thread.get("messages", [])
                    )
        context = {
            "actor": {k: actor[k] for k in ("id", "role", "tenant_id")},
            "version": current["version"],
            "actions": available_actions(db, actor),
            "pending": state.get("agent_pending"),
            "recent_action_result": recent_result,
            "org_position": None,
        }
        row = db.execute(
            "SELECT p.* FROM org_positions p JOIN employees e ON e.id=p.employee_id AND e.tenant_id=p.tenant_id WHERE p.tenant_id=? AND e.user_id=?",
            (actor["tenant_id"], actor["id"]),
        ).fetchone()
        if row:
            context["org_position"] = dict(row)
    return context
