"""A view definition drives the grid and exports; policy is re-evaluated on every read."""

import json
import secrets
import time

from fastapi import HTTPException

from app.engine.query import query
from app.engine.storage import encode


def open_view(db, actor, view_id):
    row = db.execute(
        "SELECT spec FROM meta_views WHERE tenant_id=? AND id=?", (actor["tenant_id"], view_id)
    ).fetchone()
    if not row:
        raise HTTPException(404, "View unavailable.")
    spec = json.loads(row["spec"])
    plan = {"entity": spec["entity"], "select": spec["columns"], "limit": 100}
    data = query(db, actor, plan)
    identifier = secrets.token_hex(16)
    record = {"view": view_id, "plan": plan, "expires": time.time() + 3600}
    db.execute(
        "INSERT INTO personal_views VALUES(?,?,?,?)",
        (actor["tenant_id"], actor["id"], identifier, encode(record)),
    )
    return {"id": identifier, "title": spec["label"], "expires": record["expires"], **data}


def read_view(db, actor, identifier, limit=100, offset=0):
    row = db.execute(
        "SELECT spec FROM personal_views WHERE tenant_id=? AND actor=? AND id=?",
        (actor["tenant_id"], actor["id"], identifier),
    ).fetchone()
    if not row:
        raise HTTPException(404, "View unavailable.")
    spec = json.loads(row["spec"])
    if spec["expires"] <= time.time():
        raise HTTPException(410, "View expired.")
    current = db.execute(
        "SELECT spec FROM meta_views WHERE tenant_id=? AND id=?", (actor["tenant_id"], spec["view"])
    ).fetchone()
    if not current:
        raise HTTPException(404, "View unavailable.")
    columns = json.loads(current["spec"])["columns"]
    plan = {
        **spec["plan"],
        "select": [c for c in spec["plan"]["select"] if c in columns],
        "limit": limit,
        "offset": offset,
    }
    return query(db, actor, plan)


def save_view(db, actor, identifier, columns):
    original = read_view(db, actor, identifier)
    allowed = {c["key"] for c in original["columns"]}
    if set(columns) - allowed or len(columns) != len(set(columns)):
        raise HTTPException(403, "Personal columns must stay within the allowed view.")
    row = db.execute(
        "SELECT spec FROM personal_views WHERE tenant_id=? AND actor=? AND id=?",
        (actor["tenant_id"], actor["id"], identifier),
    ).fetchone()
    value = json.loads(row["spec"])
    value["plan"]["select"] = columns
    db.execute(
        "UPDATE personal_views SET spec=? WHERE tenant_id=? AND actor=? AND id=?",
        (encode(value), actor["tenant_id"], actor["id"], identifier),
    )
    return read_view(db, actor, identifier)


def export(db, actor, identifier, kind):
    data = read_view(db, actor, identifier, limit=50000)
    from app.services.excel import export_grid

    if kind not in {"csv", "xlsx"}:
        raise HTTPException(422, "Choose CSV or XLSX.")
    mime = (
        "text/csv"
        if kind == "csv"
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    return export_grid(data["columns"], data["rows"], kind), mime
