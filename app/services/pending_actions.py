"""Unified proposal, plan-hash binding, and transactional confirmation pipeline."""

import hashlib
import json
import secrets
import time
from contextlib import nullcontext

from fastapi import HTTPException

from app.repositories.database import audit, connection


def compute_plan_hash(steps):
    canonical = json.dumps(steps, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def propose_plan(
    actor,
    conversation_id,
    operation,
    steps,
    summary,
    *,
    dry_run=None,
    not_changed=None,
    ttl_seconds=600,
    db=None,
):
    """Create a token-bound, plan-hash-bound, role-snapshot-bound proposal."""
    token = secrets.token_hex(16)
    plan_hash = compute_plan_hash(steps)
    payload = {
        "summary": summary,
        "dry_run": dry_run or {"affected_count": len(steps), "sample": []},
        "not_changed": not_changed or ["No other employees, roles, or company settings will change."],
        "steps": steps,
    }
    ext = db is not None
    with (nullcontext(db) if ext else connection()) as conn:
        if not ext:
            conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """INSERT INTO pending_actions(id,user_id,conversation_id,operation,payload,expires,used,tenant_id,role_snapshot,plan_hash,steps_json,status)
               VALUES(?,?,?,?,?,?,0,?,?,?,?,'pending')""",
            (
                token,
                actor["id"],
                conversation_id or "default",
                operation,
                json.dumps(payload, allow_nan=False),
                time.time() + ttl_seconds,
                actor["tenant_id"],
                actor["role"],
                plan_hash,
                json.dumps(steps, allow_nan=False),
            ),
        )
        audit(conn, None, actor["id"], "action_proposed", f"{operation}:{plan_hash[:12]}")
    return {
        "type": "confirmation",
        "id": token,
        "confirmation_id": token,
        "plan_hash": plan_hash,
        "operation": operation,
        "summary": summary,
        "dry_run": payload["dry_run"],
        "not_changed": payload["not_changed"],
        "expires_in": ttl_seconds,
    }


def confirm_plan(actor, token, executor, *, db=None):
    """Re-validate token, user, tenant, role snapshot, plan hash, and expiry, then execute."""
    ext = db is not None
    with (nullcontext(db) if ext else connection()) as conn:
        if not ext:
            conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM pending_actions WHERE id=? AND user_id=? AND tenant_id=?",
            (token, actor["id"], actor["tenant_id"]),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Confirmation unavailable.")
        if row["used"] or row["status"] != "pending" or row["expires"] < time.time():
            raise HTTPException(409, "Confirmation expired, used, or cancelled.")
        if row["role_snapshot"] and row["role_snapshot"] != actor["role"]:
            raise HTTPException(403, "Your role changed since this proposal was created.")
        steps = json.loads(row["steps_json"] or "[]")
        if row["plan_hash"] and compute_plan_hash(steps) != row["plan_hash"]:
            raise HTTPException(409, "Proposal integrity check failed.")

        result = executor(conn, row["operation"], steps, json.loads(row["payload"]))
        conn.execute("UPDATE pending_actions SET used=1, status='confirmed' WHERE id=?", (token,))
        audit(conn, None, actor["id"], "action_confirmed", row["operation"])
        return result


def cancel_plan(actor, token, *, db=None):
    """Cancel a pending proposal."""
    ext = db is not None
    with (nullcontext(db) if ext else connection()) as conn:
        if not ext:
            conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT id FROM pending_actions WHERE id=? AND user_id=? AND tenant_id=? AND used=0",
            (token, actor["id"], actor["tenant_id"]),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Confirmation unavailable.")
        conn.execute("UPDATE pending_actions SET used=1, status='cancelled' WHERE id=?", (token,))
        audit(conn, None, actor["id"], "action_cancelled", token)
    return {"cancelled": True, "id": token}
