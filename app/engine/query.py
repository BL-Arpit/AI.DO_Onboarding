"""One structured-plan compiler. Every identifier is from the current catalog."""

from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.engine import catalog
from app.engine.policy import authorize, pii_audit, team, visible_fields
from app.repositories.database import PostgresConnection

CORE = {
    "employees": {
        "id",
        "user_id",
        "tenant_id",
        "name",
        "email",
        "phone",
        "client",
        "track",
        "status",
        "version",
        "deleted_at",
    },
    "accounts": {"id", "tenant_id", "name", "email", "role", "disabled"},
}
TABLE = {"employees": "employees", "accounts": "users"}


class Filter(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    field: str
    op: Literal["eq", "ne", "contains", "in", "lt", "le", "gt", "ge", "is_null"] = "eq"
    value: str | int | float | bool | list[str | int] | None = None


class Query(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    entity: str
    select: list[str] | None = Field(default=None, max_length=500)
    filters: list[Filter] = Field(default_factory=list, max_length=20)
    order: list[dict[str, str]] = Field(default_factory=list, max_length=3)
    limit: int = Field(default=100, ge=1, le=50000)
    offset: int = Field(default=0, ge=0, le=1000000)


def identifier(value):
    if not value.isidentifier() or not value.isascii() or len(value) > 60:
        raise HTTPException(422, "Unknown field identifier.")
    return '"' + value + '"'


def scope_clause(db, actor, entity, permits):
    clauses, params = [], []
    for rule in permits:
        conditions, values = [], []
        roles = rule.get("target_roles")
        if roles and entity == "accounts":
            conditions.append("role IN (" + ",".join("?" for _ in roles) + ")")
            values += roles
        if rule.get("scope") == "self":
            conditions.append(("user_id" if entity == "employees" else "id") + "=?")
            values.append(actor["id"])
        elif rule.get("scope") == "team":
            ids = team(db, actor)
            conditions.append("id IN (" + ",".join("?" for _ in ids) + ")" if ids else "1=0")
            values += ids
        if actor["tenant_id"] == "default" and rule.get("default_self"):
            conditions.append("id=?")
            values.append(actor["id"])
        clauses.append("(" + " AND ".join(conditions or ["1=1"]) + ")")
        params += values
    return "(" + " OR ".join(clauses) + ")", params


def compile_query(db, actor, plan):
    plan = Query.model_validate(plan)
    catalog.current(db, actor["tenant_id"])
    permits = authorize(db, actor, plan.entity, "read")
    entity_row = db.execute(
        "SELECT spec FROM meta_entities WHERE tenant_id=? AND id=?",
        (actor["tenant_id"], plan.entity),
    ).fetchone()
    if not entity_row or plan.entity not in TABLE:
        raise HTTPException(422, "Unknown query entity.")
    all_fields = catalog.fields(db, actor["tenant_id"], plan.entity)
    core = CORE[plan.entity]
    fieldmap = {f["key"]: f for f in all_fields}
    for key in ("id", "status", "version"):
        if key in core:
            fieldmap.setdefault(key, dict(key=key, type="text", storage="core", private=False))
    permitted = {
        f["key"]: f for f in visible_fields(db, actor, plan.entity, list(fieldmap.values()))
    }
    wanted = plan.select if plan.select is not None else list(permitted)
    if set(wanted) - set(fieldmap):
        raise HTTPException(422, "A requested field is unknown or hidden from the catalog.")
    wanted = [key for key in wanted if key in permitted]
    select_params = []

    def expression(key, params):
        if key not in permitted:
            raise HTTPException(403, "This field is not visible in the compiled policy.")
        if key in core:
            return identifier(key)
        if plan.entity != "employees":
            raise HTTPException(422, "This entity has no custom-field storage.")
        params.append(key if isinstance(db, PostgresConnection) else '$."' + key + '"')
        extracted = (
            "(metadata::jsonb ->> ?)"
            if isinstance(db, PostgresConnection)
            else "json_extract(metadata,?)"
        )
        if permitted[key]["type"] == "number":
            return "CAST(" + extracted + " AS DOUBLE PRECISION)"
        if permitted[key]["type"] == "boolean" and isinstance(db, PostgresConnection):
            return "CAST(" + extracted + " AS BOOLEAN)"
        return extracted

    select = [expression(key, select_params) + " AS " + identifier(key) for key in wanted]
    # Private server-only scope columns are never copied to the response.
    select += [
        'id AS "__id"',
        'tenant_id AS "__tenant"',
        ('user_id AS "__user"' if plan.entity == "employees" else 'role AS "__role"'),
    ]
    where, where_params = ["tenant_id=?"], [actor["tenant_id"]]
    scoped, values = scope_clause(db, actor, plan.entity, permits)
    where.append(scoped)
    where_params += values
    if plan.entity == "employees":
        where.append("deleted_at IS NULL")
    operators = {"eq": "=", "ne": "!=", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}
    for condition in plan.filters:
        exp = expression(condition.field, where_params)
        if condition.op == "is_null":
            where.append(exp + " IS NULL")
        elif condition.op == "contains":
            where.append("LOWER(CAST(" + exp + " AS TEXT)) LIKE ? ESCAPE '\\'")
            where_params.append(
                "%"
                + str(condition.value)
                .lower()
                .replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
                + "%"
            )
        elif condition.op == "in":
            if not isinstance(condition.value, list) or len(condition.value) > 100:
                raise HTTPException(422, "Use a list of at most 100 filter values.")
            where.append(
                exp + " IN (" + ",".join("?" for _ in condition.value) + ")"
                if condition.value
                else "1=0"
            )
            where_params += condition.value
        else:
            where.append(exp + operators[condition.op] + "?")
            where_params.append(condition.value)
    order, order_params = [], []
    for item in plan.order:
        if set(item) - {"field", "direction"}:
            raise HTTPException(422, "Unknown ordering option.")
        direction = item.get("direction", "asc").lower()
        if direction not in {"asc", "desc"}:
            raise HTTPException(422, "Choose ascending or descending order.")
        order.append(expression(item.get("field", "id"), order_params) + " " + direction.upper())
    sql = (
        "SELECT "
        + ",".join(select)
        + " FROM "
        + TABLE[plan.entity]
        + " WHERE "
        + " AND ".join(where)
    )
    sql += " ORDER BY " + ",".join(order or ["id ASC"]) + " LIMIT ? OFFSET ?"
    return (
        sql,
        select_params + where_params + order_params + [plan.limit, plan.offset],
        [permitted[k] for k in wanted],
    )


def query(db, actor, plan):
    sql, params, selected = compile_query(db, actor, plan)
    result = []
    masks = {}
    team_ids = (
        set(team(db, actor))
        if any(r.get("scope") == "team" for r in authorize(db, actor, plan["entity"], "read"))
        else set()
    )
    for row in db.execute(sql, tuple(params)):
        target = dict(
            id=row["__id"],
            tenant_id=row["__tenant"],
            user_id=row["__user"] if "__user" in row.keys() else None,
            role=row["__role"] if "__role" in row.keys() else None,
        )
        mask = (
            target.get("role"),
            target["id"] == actor["id"],
            target.get("user_id") == actor["id"],
            target["id"] in team_ids,
        )
        if mask not in masks:
            masks[mask] = visible_fields(db, actor, plan["entity"], selected, target=target)
        allowed = masks[mask]
        result.append({f["key"]: row[f["key"]] for f in allowed})
    pii_audit(db, actor, plan["entity"], selected, len(result))
    return {"columns": selected, "rows": result, "count": len(result)}
