"""Single-use, actor-bound server proposals. Every applied change is transactional."""

import json
import secrets
import time

from fastapi import HTTPException

from app.repositories.database import audit, connection


def propose(actor, operation, payload):
    token = secrets.token_hex(16)
    with connection() as db:
        db.execute(
            "INSERT INTO feature_confirmations(id,tenant_id,actor,operation,payload,expires,used) VALUES(?,?,?,?,?,?,0)",
            (
                token,
                actor["tenant_id"],
                actor["id"],
                operation,
                json.dumps(payload, allow_nan=False),
                time.time() + 600,
            ),
        )
        audit(db, None, actor["id"], "feature_proposed", operation)
    return {"confirmation_id": token, "operation": operation, "expires_in": 600}


def consume(actor, token, operation, handler):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT * FROM feature_confirmations WHERE id=? AND actor=? AND tenant_id=?",
            (token, actor["id"], actor["tenant_id"]),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Confirmation unavailable.")
        if row["used"] or row["expires"] < time.time() or row["operation"] != operation:
            raise HTTPException(409, "Confirmation expired, used or replaced.")
        result = handler(db, json.loads(row["payload"]))
        db.execute("UPDATE feature_confirmations SET used=1 WHERE id=?", (token,))
        audit(db, None, actor["id"], "feature_confirmed", operation)
        return result
