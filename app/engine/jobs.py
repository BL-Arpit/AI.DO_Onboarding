"""DB-backed background job queue and in-process worker (no Celery/Redis)."""

import json
import secrets
import time

from app.repositories.database import connection


def enqueue_job(db, tenant_id, kind, payload, *, idempotency_key=None, delay_seconds=0):
    now = time.time()
    if idempotency_key:
        existing = db.execute(
            "SELECT id FROM jobs WHERE tenant_id=? AND idempotency_key=?", (tenant_id, idempotency_key)
        ).fetchone()
        if existing:
            return existing["id"]
    jid = secrets.token_hex(12)
    db.execute(
        """INSERT INTO jobs(id,tenant_id,kind,payload_json,status,attempts,max_attempts,run_after,last_error,idempotency_key,created_at,updated_at)
           VALUES(?,?,?,?,'pending',0,3,?,'',?,?,?)""",
        (jid, tenant_id, kind, json.dumps(payload), now + delay_seconds, idempotency_key, now, now),
    )
    return jid


def drain_jobs(handlers, limit=10):
    """Process due pending jobs in-process."""
    now = time.time()
    processed = 0
    with connection() as db:
        rows = db.execute(
            "SELECT * FROM jobs WHERE status='pending' AND run_after<=? ORDER BY created_at ASC LIMIT ?",
            (now, limit),
        ).fetchall()
        for row in rows:
            handler = handlers.get(row["kind"])
            if not handler:
                continue
            try:
                handler(db, row["tenant_id"], json.loads(row["payload_json"]))
                db.execute("UPDATE jobs SET status='done', updated_at=? WHERE id=?", (time.time(), row["id"]))
                processed += 1
            except Exception as exc:
                attempts = row["attempts"] + 1
                status = "failed" if attempts >= row["max_attempts"] else "pending"
                db.execute(
                    "UPDATE jobs SET attempts=?, status=?, last_error=?, updated_at=? WHERE id=?",
                    (attempts, status, str(exc)[:500], time.time(), row["id"]),
                )
    return processed
