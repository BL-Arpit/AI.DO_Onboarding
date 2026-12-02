"""Transactional SQL outbox -> rebuildable role-filtered Qdrant business index.

No raw conversation, document text, email, phone, bank or credentials are embedded.
The master collection has server-defined role views (not copied slave databases).
"""

import hashlib
import json
import logging
import os
import re
import uuid

import httpx

from app.repositories.database import connection
from app.security.policy import authorize_account, vector_filter
from app.services.embeddings import embed

log = logging.getLogger(__name__)
DEFAULT_COLLECTION = "aido_business_context_v2"


def initialize():
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS one_company_owner ON users(tenant_id) WHERE role='owner' AND tenant_id<>'default'"
        )
        db.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS one_company_super_admin ON users(tenant_id) WHERE role='super_admin' AND tenant_id<>'default'"
        )
        db.execute("""CREATE TABLE IF NOT EXISTS search_index_outbox (
            entity_type TEXT NOT NULL, entity_id TEXT NOT NULL, tenant_id TEXT NOT NULL,
            revision INTEGER NOT NULL DEFAULT 1, attempts INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(entity_type,entity_id))""")
        db.execute("CREATE TABLE IF NOT EXISTS context_index_migrations (id TEXT PRIMARY KEY)")
        if not db.execute(
            "SELECT 1 FROM context_index_migrations WHERE id='business-v2'"
        ).fetchone():
            for table, kind in (("users", "account"), ("employees", "employee")):
                for row in db.execute("SELECT id,tenant_id FROM " + table).fetchall():
                    enqueue(db, kind, row["id"], row["tenant_id"])
            db.execute("INSERT INTO context_index_migrations(id) VALUES('business-v2')")


def enqueue(db, kind, entity_id, tenant_id):
    if kind not in {"account", "employee"}:
        raise ValueError("Unsupported index entity")
    db.execute(
        """INSERT INTO search_index_outbox(entity_type,entity_id,tenant_id) VALUES(?,?,?)
        ON CONFLICT(entity_type,entity_id) DO UPDATE SET tenant_id=excluded.tenant_id,
        revision=search_index_outbox.revision+1""",
        (kind, entity_id, tenant_id),
    )


def settings():
    url = os.getenv("QDRANT_URL", "").strip().rstrip("/")
    collection = os.getenv("QDRANT_CONTEXT_COLLECTION", DEFAULT_COLLECTION)
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", collection):
        raise ValueError("Invalid context collection")
    key = os.getenv("QDRANT_API_KEY", "").strip()
    return url, "/collections/" + collection, {"api-key": key} if key else {}


def snapshot(kind, entity_id, tenant_id):
    with connection() as db:
        if kind == "employee":
            employee = db.execute(
                "SELECT * FROM employees WHERE id=? AND tenant_id=?", (entity_id, tenant_id)
            ).fetchone()
            uid = employee["user_id"] if employee else None
        else:
            uid = entity_id
            employee = db.execute(
                "SELECT * FROM employees WHERE user_id=? AND tenant_id=?", (uid, tenant_id)
            ).fetchone()
        row = (
            db.execute(
                "SELECT * FROM users WHERE id=? AND tenant_id=?", (uid, tenant_id)
            ).fetchone()
            if uid
            else None
        )
        if not row or row["disabled"] or (employee and employee["deleted_at"] is not None):
            return None
        safe = {k: row[k] for k in ("name", "role")}
        if employee:
            metadata = json.loads(employee["metadata"])
            safe.update(
                {
                    k: metadata[k]
                    for k in ("department", "designation", "skills", "joining_date")
                    if k in metadata
                }
            )
            safe["status"] = employee["status"]
        marker = json.dumps(
            {
                "safe": safe,
                "account_version": row["account_version"],
                "employee_version": employee["version"] if employee else None,
            },
            sort_keys=True,
        )
        payload = {
            "tenant_id": tenant_id,
            "user_id": row["id"],
            "subject_role": row["role"],
            "entity_type": kind,
            "entity_id": entity_id,
            "signature": hashlib.sha256(marker.encode()).hexdigest(),
        }
        return safe, payload


def point_id(kind, eid):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "aido-business:" + kind + ":" + eid))


def drain(tenant_id, limit=20):
    url, path, headers = settings()
    if not url:
        return 0
    with connection() as db:
        jobs = [
            dict(j)
            for j in db.execute(
                "SELECT * FROM search_index_outbox WHERE tenant_id=? ORDER BY entity_type,entity_id LIMIT ?",
                (tenant_id, max(1, min(limit, 100))),
            )
        ]
    if not jobs:
        return 0
    done = 0
    try:
        with httpx.Client(
            base_url=url, headers=headers, timeout=httpx.Timeout(5, connect=2)
        ) as client:
            response = client.get(path)
            if response.status_code == 404:
                response = client.put(path, json={"vectors": {"size": 64, "distance": "Cosine"}})
            if response.status_code != 409:
                response.raise_for_status()
            for key in ("tenant_id", "subject_role", "user_id"):
                response = client.put(
                    path + "/index", json={"field_name": key, "field_schema": "keyword"}
                )
                if response.status_code != 409:
                    response.raise_for_status()
            for job in jobs:
                current = snapshot(job["entity_type"], job["entity_id"], tenant_id)
                pid = point_id(job["entity_type"], job["entity_id"])
                if current:
                    safe, payload = current
                    response = client.put(
                        path + "/points",
                        params={"wait": "true"},
                        json={
                            "points": [
                                {
                                    "id": pid,
                                    "vector": embed(json.dumps(safe, ensure_ascii=False)),
                                    "payload": payload,
                                }
                            ]
                        },
                    )
                else:
                    response = client.post(
                        path + "/points/delete", params={"wait": "true"}, json={"points": [pid]}
                    )
                response.raise_for_status()
                with connection() as db:
                    db.execute(
                        "DELETE FROM search_index_outbox WHERE entity_type=? AND entity_id=? AND revision=?",
                        (job["entity_type"], job["entity_id"], job["revision"]),
                    )
                done += 1
    except (httpx.HTTPError, OSError, ValueError, KeyError, ImportError):
        log.warning("Business index unavailable; committed SQL changes and retry queue retained")
        with connection() as db:
            db.execute(
                "UPDATE search_index_outbox SET attempts=attempts+1 WHERE tenant_id=?", (tenant_id,)
            )
    return done


def search(query, actor, limit=10):
    url, path, headers = settings()
    filters = vector_filter(actor)
    if not url:
        return []
    # Queries are never indexed; mask obvious contact/document numbers before embedding.
    text = re.sub(r"\b\d{6,}\b", "[number]", query)
    text = re.sub(r"\S+@\S+", "[email]", text)
    with httpx.Client(base_url=url, headers=headers, timeout=5) as client:
        response = client.post(
            path + "/points/query",
            json={
                "query": embed(text),
                "filter": filters,
                "limit": max(1, min(limit, 25)),
                "with_payload": True,
            },
        )
        if response.status_code == 404:
            return []
        response.raise_for_status()
    results = []
    for hit in response.json()["result"]["points"]:
        payload = hit.get("payload") or {}
        if payload.get("tenant_id") != actor["tenant_id"] or payload.get("entity_type") not in {
            "account",
            "employee",
        }:
            continue
        current = snapshot(payload["entity_type"], payload.get("entity_id"), actor["tenant_id"])
        if not current or current[1] != payload:
            continue
        with connection() as db:
            row = db.execute(
                "SELECT * FROM users WHERE id=? AND tenant_id=?",
                (payload["user_id"], actor["tenant_id"]),
            ).fetchone()
        if not row:
            continue
        try:
            authorize_account(actor, row)
        except Exception as exc:
            from fastapi import HTTPException

            if isinstance(exc, HTTPException):
                continue
            raise
        results.append({"name": row["name"], "role": row["role"], "id": row["id"]})
    return results


async def worker():
    """Bounded retry loop; SQL remains available if Qdrant is offline."""
    import asyncio

    def batch():
        with connection() as db:
            tenants = [
                r["tenant_id"]
                for r in db.execute("SELECT DISTINCT tenant_id FROM search_index_outbox LIMIT 10")
            ]
        for tid in tenants:
            drain(tid, limit=10)

    while True:
        try:
            await asyncio.to_thread(batch)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.warning("Context retry deferred; SQL records preserved")
        await asyncio.sleep(30)
