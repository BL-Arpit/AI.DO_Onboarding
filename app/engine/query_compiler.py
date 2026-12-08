"""Structured query compiler: whitelisted catalog identifiers, parameterized SQL, tenant & row scope."""

import json

from fastapi import HTTPException

from app.engine.catalog import load_catalog
from app.repositories.database import PostgresConnection

ALLOWED_OPS = {"=", "!=", "like", "in", "gt", "lt"}
CORE_COLUMNS = {"id", "user_id", "tenant_id", "name", "email", "phone", "client", "track", "status", "version", "deleted_at"}
MAX_LIMIT = 100
DEFAULT_LIMIT = 25


def _field_expr(key, storage, is_postgres):
    if key in CORE_COLUMNS or storage == "column":
        return key, []
    if is_postgres:
        return "(CAST(metadata AS jsonb) ->> ?)", [key]
    return "CAST(json_extract(metadata, ?) AS TEXT)", ["$." + key]


def compile_read_query(plan, actor, db):
    """Compile a structured read plan {entity, select, filters, order, limit} into parameterized SQL."""
    entity = plan.get("entity", "employee")
    catalog = load_catalog(actor["tenant_id"], db=db)
    ent = next((e for e in catalog["entities"] if e["key"] == entity), None)
    if not ent:
        raise HTTPException(422, f"Unknown entity '{entity}'.")

    fields = {f["key"]: f for f in catalog["fields"] if f["entity_key"] == entity}
    allowed_keys = set(fields) | {"id", "status", "version"}

    select = plan.get("select") or [f["key"] for f in catalog["fields"] if f["entity_key"] == entity][:10]
    for col in select:
        if col not in allowed_keys:
            raise HTTPException(422, f"Unknown field '{col}'.")

    is_pg = isinstance(db, PostgresConnection)
    table = ent["table_name"]
    where = ["tenant_id=?"]
    params = [actor["tenant_id"]]
    if table == "employees":
        where.append("deleted_at IS NULL")

    # Row-level scope injection
    if actor["role"] == "employee":
        if table == "employees":
            where.append("user_id=?")
            params.append(actor["id"])
        else:
            where.append("id=?")
            params.append(actor["id"])

    for flt in plan.get("filters") or []:
        f_key = flt.get("field", "")
        op = flt.get("op", "=")
        val = flt.get("value")
        if f_key not in allowed_keys:
            raise HTTPException(422, f"Unknown filter field '{f_key}'.")
        if op not in ALLOWED_OPS:
            raise HTTPException(422, f"Unsupported filter op '{op}'.")
        storage = fields.get(f_key, {}).get("storage", "column")
        expr, ep = _field_expr(f_key, storage, is_pg)
        if op == "like":
            where.append(f"LOWER({expr}) LIKE LOWER(?)")
            params.extend([*ep, f"%{val}%"])
        elif op == "in":
            if not isinstance(val, (list, tuple)) or not val:
                raise HTTPException(422, "Filter 'in' requires a non-empty list.")
            marks = ",".join("?" for _ in val)
            where.append(f"{expr} IN ({marks})")
            params.extend([*ep, *val])
        else:
            sql_op = {"=": "=", "!=": "<>", "gt": ">", "lt": "<"}[op]
            where.append(f"{expr} {sql_op} ?")
            params.extend([*ep, val])

    limit = max(1, min(int(plan.get("limit") or DEFAULT_LIMIT), MAX_LIMIT))
    order_clauses = []
    for ord_item in plan.get("order") or []:
        ok = ord_item.get("field", "")
        od = "DESC" if str(ord_item.get("dir", "asc")).lower() == "desc" else "ASC"
        if ok not in allowed_keys:
            raise HTTPException(422, f"Unknown order field '{ok}'.")
        storage = fields.get(ok, {}).get("storage", "column")
        expr, ep = _field_expr(ok, storage, is_pg)
        order_clauses.append(f"{expr} {od}")
        params.extend(ep)

    order_sql = (" ORDER BY " + ", ".join(order_clauses)) if order_clauses else " ORDER BY id ASC"
    sql = f"SELECT * FROM {table} WHERE {' AND '.join(where)}{order_sql} LIMIT ?"
    params.append(limit)
    return sql, tuple(params), select, fields


def execute_read_query(plan, actor, db):
    """Compile, execute, and apply column masks."""
    sql, params, select, fields = compile_read_query(plan, actor, db)
    rows = db.execute(sql, params).fetchall()
    can_see_pii = actor["role"] in ("super_admin", "owner")
    out = []
    for r in rows:
        d = dict(r)
        meta = json.loads(d.get("metadata") or "{}") if "metadata" in d else {}
        item = {}
        for col in select:
            if fields.get(col, {}).get("pii") and not can_see_pii:
                continue
            item[col] = d[col] if col in d else meta.get(col)
        out.append(item)
    return out
