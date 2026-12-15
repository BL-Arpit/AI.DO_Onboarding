"""One registry, proposal store and actor-bound confirmation/saga executor."""

import hashlib
import json
import secrets
import time
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Callable

from fastapi import HTTPException
from jsonschema import Draft202012Validator

from app.engine import catalog
from app.engine.policy import authorize
from app.engine.storage import audit, encode, version
from app.repositories.database import connection


@dataclass(frozen=True)
class Action:
    id: str
    schema: dict
    resource: str
    permission: str
    preview: Callable
    execute: Callable
    compensate: Callable | None = None


REGISTRY: dict[str, Action] = {}
PROJECTED = ContextVar("projected_plan_records", default={})


def resolve(value, results):
    if isinstance(value, dict):
        if set(value) == {"from_step", "field"}:
            index, field = value["from_step"], value["field"]
            if type(index) is not int or index not in results or field not in results[index]:
                raise HTTPException(
                    422, "A step reference must name a result from an earlier step."
                )
            return results[index][field]
        return {k: resolve(v, results) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, results) for v in value]
    return value


def register(action):
    Draft202012Validator.check_schema(action.schema)
    REGISTRY[action.id] = action


def install(db, tenant):
    from app.engine import modules

    modules.load()
    from app.engine import accounts, delivery

    accounts.install(db, tenant)
    delivery.install()
    from app.engine import setup

    setup.install()
    from app.engine import domain, records

    domain.install(db, tenant)
    records.install(db, tenant)
    for key, action in REGISTRY.items():
        spec = {
            "id": key,
            "schema": action.schema,
            "resource": action.resource,
            "permission": action.permission,
        }
        db.execute(
            "INSERT INTO meta_actions VALUES(?,?,?,1) ON CONFLICT(tenant_id,id) DO UPDATE SET spec=excluded.spec",
            (tenant, key, encode(spec)),
        )


def validate(db, actor, step):
    current = db.execute(
        "SELECT role,disabled,must_change FROM users WHERE id=? AND tenant_id=?",
        (actor["id"], actor["tenant_id"]),
    ).fetchone()
    if (
        not current
        or current["disabled"]
        or current["must_change"]
        or current["role"] != actor["role"]
    ):
        raise HTTPException(403, "The current account cannot perform this action.")
    if not isinstance(step, dict) or set(step) - {"action", "arguments"}:
        raise HTTPException(422, "A plan step needs an action and its arguments.")
    name = step.get("action")
    stored = db.execute(
        "SELECT spec FROM meta_actions WHERE tenant_id=? AND id=? AND enabled=1",
        (actor["tenant_id"], name),
    ).fetchone()
    action = REGISTRY.get(name)
    if not action or not stored:
        raise HTTPException(422, "This action is not installed for the company.")
    authorize(db, actor, action.resource, action.permission)
    errors = sorted(
        Draft202012Validator(action.schema).iter_errors(step.get("arguments", {})),
        key=lambda e: list(map(str, e.path)),
    )
    if errors:
        raise HTTPException(
            422,
            {
                "errors": [
                    {"field": ".".join(map(str, e.path)), "message": e.message} for e in errors[:8]
                ]
            },
        )
    return action


def propose(actor, steps, thread_id="", ttl=600):
    if not isinstance(steps, list) or not 1 <= len(steps) <= 12:
        raise HTTPException(422, "Use between one and twelve ordered actions.")
    if len(steps) != 1 and any(
        isinstance(step, dict) and step.get("action") == "company.setup" for step in steps
    ):
        raise HTTPException(422, "Confirm company setup before preparing other actions.")
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        catalog.current(db, actor["tenant_id"])
        install(db, actor["tenant_id"])
        previews = []
        projected_results = {}
        projected_records = {}
        context = PROJECTED.set(projected_records)
        try:
            for index, step in enumerate(steps):
                if not isinstance(step, dict):
                    raise HTTPException(422, "Each plan step must be an object.")
                expanded = {
                    **step,
                    "arguments": resolve(step.get("arguments", {}), projected_results),
                }
                action = validate(db, actor, expanded)
                preview = action.preview(db, actor, expanded["arguments"])
                previews.append(preview)
                projected_results[index] = preview.get("result_preview", {})
                for record in preview.get("projected_records", []):
                    projected_records[record["id"]] = record
        finally:
            PROJECTED.reset(context)
        payload = {"steps": steps, "previews": previews}
        encoded = encode(payload)
        digest = hashlib.sha256(encoded.encode()).hexdigest()
        token = secrets.token_urlsafe(32)
        key = hashlib.sha256(token.encode()).hexdigest()
        expires = time.time() + max(30, min(ttl, 600))
        db.execute(
            "INSERT INTO pending_actions(id,user_id,conversation_id,operation,payload,expires,used,tenant_id,role_snapshot,plan_hash,status,policy_version,bulk_ack) VALUES(?,?,?,'agent.bundle',?,?,0,?,?,?,'pending',?,0)",
            (
                key,
                actor["id"],
                thread_id,
                encoded,
                expires,
                actor["tenant_id"],
                actor["role"],
                digest,
                version(db, actor["tenant_id"]),
            ),
        )
        audit(db, actor, "plan.proposed", key, {"hash": digest, "steps": len(steps)})
    return {
        "token": token,
        "plan_hash": digest,
        "expires": expires,
        "steps": steps,
        "dry_run": previews,
        "requires_bulk_ack": sum(p.get("count", 0) for p in previews) > 100,
        "unchanged": [
            "Other tenants",
            "Unselected records",
            "Permissions not covered by this plan",
        ],
    }


def pending_row(db, actor, token):
    if not isinstance(token, str) or len(token) > 100:
        raise HTTPException(404, "Action unavailable.")
    key = hashlib.sha256(token.encode()).hexdigest()
    row = db.execute(
        "SELECT * FROM pending_actions WHERE id=? AND user_id=? AND tenant_id=? AND operation='agent.bundle'",
        (key, actor["id"], actor["tenant_id"]),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Action unavailable.")
    if row["expires"] <= time.time():
        raise HTTPException(409, "Action expired. Request a new preview.")
    if row["role_snapshot"] != actor["role"] or row["policy_version"] != version(
        db, actor["tenant_id"]
    ):
        raise HTTPException(409, "Your role or company policy changed. Review a new preview.")
    if hashlib.sha256(row["payload"].encode()).hexdigest() != row["plan_hash"]:
        raise HTTPException(409, "The action plan no longer matches its preview.")
    current = db.execute(
        "SELECT role,disabled,must_change FROM users WHERE id=? AND tenant_id=?",
        (actor["id"], actor["tenant_id"]),
    ).fetchone()
    if (
        not current
        or current["disabled"]
        or current["must_change"]
        or current["role"] != row["role_snapshot"]
    ):
        raise HTTPException(403, "The current account cannot confirm this plan.")
    return dict(row)


def cancel(actor, token):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row = pending_row(db, actor, token)
        if row["status"] != "pending" or row["used"]:
            raise HTTPException(409, "This plan is no longer pending.")
        db.execute("UPDATE pending_actions SET status='cancelled',used=1 WHERE id=?", (row["id"],))
        audit(db, actor, "plan.cancelled", row["id"], {})
        return {"status": "cancelled", "plan_hash": row["plan_hash"]}


def check_preconditions(db, actor, preview):
    for item in preview.get("versions", []):
        if str(item["id"]).startswith("planned:"):
            continue
        table = {
            "employees": "employees",
            "accounts": "users",
            "workflow": "workflow_instances",
        }.get(item["entity"])
        if not table:
            raise HTTPException(422, "Invalid version precondition.")
        if table == "users":
            row = db.execute(
                "SELECT name,email,role,disabled FROM users WHERE id=? AND tenant_id=?",
                (item["id"], actor["tenant_id"]),
            ).fetchone()
            actual = hashlib.sha256(encode(dict(row)).encode()).hexdigest() if row else None
        else:
            row = db.execute(
                f"SELECT version FROM {table} WHERE id=? AND tenant_id=?",
                (item["id"], actor["tenant_id"]),
            ).fetchone()
            actual = row["version"] if row else None
        if actual != item["version"]:
            raise HTTPException(409, "A selected record changed. Request a new preview.")


def confirm(actor, token, bulk_ack=False):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row = pending_row(db, actor, token)
        if row["status"] == "completed":
            return json.loads(row["result"])
        if row["used"] or row["status"] != "pending":
            raise HTTPException(409, "The plan was already processed or cancelled.")
        payload = json.loads(row["payload"])
        if sum(p.get("count", 0) for p in payload["previews"]) > 100 and not bulk_ack:
            raise HTTPException(422, "Confirm the additional bulk-operation acknowledgement.")
        for step, preview in zip(payload["steps"], payload["previews"]):
            results = {i: p.get("result_preview", {}) for i, p in enumerate(payload["previews"])}
            validate(db, actor, {**step, "arguments": resolve(step.get("arguments", {}), results)})
            check_preconditions(db, actor, preview)
        db.execute(
            "UPDATE pending_actions SET status='running',used=1,bulk_ack=? WHERE id=?",
            (int(bulk_ack), row["id"]),
        )
    completed = []
    # Each committed step has an idempotency record in the same transaction.
    for index, step in enumerate(payload["steps"]):
        try:
            with connection() as db:
                db.execute("BEGIN IMMEDIATE")
                expanded = {
                    **step,
                    "arguments": resolve(
                        step.get("arguments", {}), {s["step"]: s["result"] for s in completed}
                    ),
                }
                action = validate(db, actor, expanded)
                prior = db.execute(
                    "SELECT result FROM agent_step_results WHERE tenant_id=? AND plan_id=? AND step=?",
                    (actor["tenant_id"], row["id"], index),
                ).fetchone()
                if prior:
                    result = json.loads(prior["result"])
                else:
                    check_preconditions(db, actor, payload["previews"][index])
                    result = action.execute(
                        db, actor, expanded["arguments"], f"{row['id']}:{index}"
                    )
                    db.execute(
                        "INSERT INTO agent_step_results VALUES(?,?,?,?)",
                        (actor["tenant_id"], row["id"], index, encode(result)),
                    )
                    audit(
                        db,
                        actor,
                        "action.executed",
                        step["action"],
                        {"plan_hash": row["plan_hash"], "step": index},
                    )
                completed.append({"step": index, "action": step["action"], "result": result})
        except Exception as exc:
            compensations = []
            for done in reversed(completed):
                handler = REGISTRY[done["action"]].compensate
                if handler:
                    try:
                        with connection() as db:
                            db.execute("BEGIN IMMEDIATE")
                            undone = handler(
                                db, actor, done["result"], f"{row['id']}:{done['step']}:compensate"
                            )
                            audit(
                                db, actor, "action.compensated", done["action"], {"result": undone}
                            )
                            compensations.append(
                                {"step": done["step"], "status": "compensated", "result": undone}
                            )
                    except Exception:
                        compensations.append(
                            {"step": done["step"], "status": "manual_review_required"}
                        )
            result = {
                "status": "partial" if completed else "failed",
                "completed": completed,
                "compensations": compensations,
                "failed_step": index,
                "unexecuted": list(range(index + 1, len(payload["steps"]))),
                "error": getattr(exc, "detail", "The action failed; review the recorded state."),
            }
            with connection() as db:
                db.execute(
                    "UPDATE pending_actions SET status=?,result=? WHERE id=? AND tenant_id=?",
                    (result["status"], encode(result), row["id"], actor["tenant_id"]),
                )
                audit(db, actor, "plan.stopped", row["id"], result)
            return result
    result = {"status": "completed", "completed": completed, "plan_hash": row["plan_hash"]}
    with connection() as db:
        db.execute(
            "UPDATE pending_actions SET status='completed',result=? WHERE id=? AND tenant_id=?",
            (encode(result), row["id"], actor["tenant_id"]),
        )
    return result
