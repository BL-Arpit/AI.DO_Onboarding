"""Seed a new private thread with recent read-only messages. Never import old approval tokens."""

from aido.observability import telemetry as obs


import os
from sqlalchemy import select
from fastapi import HTTPException
from aido.storage.database import rows


@obs.traced("history.import")
def recent(db, c, a):
    """Import recent text for a first thread unless a workspace reset excludes legacy history."""
    if db.reset_runs is not None and c.scalar(
        select(db.reset_runs.c.id).where(db.reset_runs.c.tenant == a["tenant"]).limit(1)
    ):
        return []
    if db.previous is not None:
        t = db.previous
        result = rows(
            c,
            select(t.c.role, t.c.content)
            .where(t.c.tenant == a["tenant"], t.c.actor == a["id"])
            .order_by(t.c.created.desc())
            .limit(60),
        )
        if result:
            return result[::-1]
    uri = os.getenv("MONGODB_URI")
    if uri:
        from pymongo import MongoClient
        from pymongo.errors import PyMongoError

        try:
            with MongoClient(
                uri, serverSelectionTimeoutMS=3000, socketTimeoutMS=4000
            ) as client:
                coll = client[os.getenv("MONGODB_DATABASE", "aido")][
                    os.getenv(
                        "MONGODB_CONVERSATION_COLLECTION", "agent_private_threads_v2"
                    )
                ]
                record = coll.find_one(
                    dict(
                        user_id=a["id"],
                        agent="onboarding",
                        namespace="private_agent_v2",
                    ),
                    {"messages": {"$slice": -60}},
                    sort=[("updated", -1)],
                )
                if record:
                    return [
                        dict(
                            role=m.get("role"),
                            content=m.get("text", m.get("content", "")),
                        )
                        for m in record.get("messages", [])
                    ]
        except PyMongoError:
            raise HTTPException(503, "Previous conversation store unavailable.")
    if db.earlier is not None:
        t = db.earlier
        return rows(
            c,
            select(t.c.role, t.c.content)
            .where(t.c.user_id == a["id"])
            .order_by(t.c.created.desc(), t.c.id.desc())
            .limit(60),
        )[::-1]
    return []
