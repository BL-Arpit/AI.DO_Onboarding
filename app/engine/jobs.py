"""Leased SQL outbox; jobs carry identifiers, never credentials or invitation tokens."""

import json
import secrets
import time

from app.engine.storage import audit, encode
from app.repositories.database import connection

HANDLERS = {}
SUBSCRIBERS = {}


def enqueue(db, tenant, kind, payload, idem, available=None):
    identifier = secrets.token_hex(16)
    db.execute(
        "INSERT INTO jobs(id,tenant_id,kind,payload,idem,available) VALUES(?,?,?,?,?,?) ON CONFLICT(tenant_id,idem) DO NOTHING",
        (identifier, tenant, kind, encode(payload), idem, available or time.time()),
    )
    return db.execute(
        "SELECT id FROM jobs WHERE tenant_id=? AND idem=?", (tenant, idem)
    ).fetchone()["id"]


def emit(db, actor, kind, payload, idem):
    parent = idem.split(":")[0]
    if db.execute(
        "SELECT id FROM pending_actions WHERE id=? AND tenant_id=? AND operation='agent.bundle'",
        (parent, actor["tenant_id"]),
    ).fetchone():
        payload = {**payload, "plan": parent}
    event = secrets.token_hex(16)
    db.execute(
        "INSERT INTO domain_events VALUES(?,?,?,?,?)",
        (actor["tenant_id"], event, kind, encode(payload), time.time()),
    )
    for target in SUBSCRIBERS.get(kind, ()):
        enqueue(db, actor["tenant_id"], target, {"event": event, **payload}, idem + ":" + target)
    return event


def run_one():
    owner = secrets.token_hex(16)
    now = time.time()
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT * FROM jobs WHERE attempts<5 AND available<=? AND (status='pending' OR (status='running' AND lease_until<?)) ORDER BY available,id LIMIT 1",
            (now, now),
        ).fetchone()
        if not row:
            return None
        row = dict(row)
        plan = json.loads(row["payload"]).get("plan")
        if plan:
            parent = db.execute(
                "SELECT status FROM pending_actions WHERE id=? AND tenant_id=?",
                (plan, json.loads(row["payload"]).get("plan_tenant", row["tenant_id"])),
            ).fetchone()
            if not parent or parent["status"] in {"failed", "partial", "cancelled"}:
                db.execute("UPDATE jobs SET status='cancelled' WHERE id=?", (row["id"],))
                return {"id": row["id"], "status": "cancelled"}
            if parent["status"] != "completed":
                db.execute("UPDATE jobs SET available=? WHERE id=?", (now + 2, row["id"]))
                return None
        db.execute(
            "UPDATE jobs SET status='running',attempts=attempts+1,lease_until=?,lease_owner=? WHERE id=?",
            (now + 120, owner, row["id"]),
        )
    try:
        handler = HANDLERS.get(row["kind"])
        if handler is None:
            raise ValueError("No registered job handler")
        result = handler(row["tenant_id"], json.loads(row["payload"]), row["idem"])
        state, delay = "completed", 0
    except Exception:
        result = {"error": "Delivery failed; consult the audit trace without exposing credentials."}
        state, delay = (
            ("failed" if row["attempts"] + 1 >= 5 else "pending"),
            min(300, 2 ** (row["attempts"] + 1)),
        )
    with connection() as db:
        db.execute(
            "UPDATE jobs SET status=?,result=?,available=?,lease_until=0,lease_owner=NULL WHERE id=? AND lease_owner=?",
            (state, encode(result), time.time() + delay, row["id"], owner),
        )
    return {"id": row["id"], "status": state}


async def worker():
    import asyncio

    while True:
        try:
            result = await asyncio.to_thread(run_one)
        except Exception:
            result = None
        await asyncio.sleep(0.2 if result else 2)


def notify(tenant, payload, idem):
    with connection() as db:
        actor = {"tenant_id": tenant, "id": payload.get("actor", "system")}
        audit(db, actor, "notification.ready", payload.get("record_id", ""), payload)
    return {"status": "in_app", "idempotency_key": idem}


HANDLERS["notification"] = notify
SUBSCRIBERS["workflow.advanced"] = ("notification",)
SUBSCRIBERS["employee.created"] = ("notification",)
