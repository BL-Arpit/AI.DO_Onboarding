"""Evaluate trusted blueprint expressions and enforce tenant, role and ownership rules."""

import re, unicodedata
from jsonschema import Draft202012Validator, FormatChecker
from sqlalchemy import select
from fastapi import HTTPException
from database import config, decode, one, require, rows

bindings = config("legacy-bindings")


def validate(schema, data):
    err = next(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(data),
        None,
    )
    if err:
        raise HTTPException(422, err.message[:200])


def path(obj, key):
    for part in key.split("."):
        obj = obj.get(part) if isinstance(obj, dict) else None
    return obj


def evaluate(x, ctx):
    if isinstance(x, list):
        return [evaluate(i, ctx) for i in x]
    if not isinstance(x, dict):
        return x
    if "$" in x:
        return path(ctx, x["$"])
    if "$merge" in x:
        return {k: v for item in evaluate(x["$merge"], ctx) for k, v in item.items()}
    op = x.get("op")
    if not op:
        return {k: evaluate(v, ctx) for k, v in x.items()}
    if op in ("every", "filter", "map"):
        seq = evaluate(x["list"], ctx) or []

        def ev(i):
            return evaluate(x["value" if op == "map" else "test"], {**ctx, x["as"]: i})

        if op == "every":
            return all(ev(i) for i in seq)
        if op == "filter":
            return [i for i in seq if ev(i)]
        return [ev(i) for i in seq]
    args = evaluate(x.get("args", []), ctx)
    a, b = (args + [None, None])[:2]
    return {
        "eq": lambda: a == b,
        "ne": lambda: a != b,
        "in": lambda: a in (b or []),
        "and": lambda: all(args),
        "or": lambda: any(args),
        "not": lambda: not a,
        "present": lambda: a is not None and str(a).strip() != "",
        "normalize": lambda: re.sub(
            r"[^\w]+", " ", unicodedata.normalize("NFKC", str(a or "")).casefold()
        ).strip(),
        "lt": lambda: a is not None and b is not None and a < b,
        "gte": lambda: a is not None and b is not None and a >= b,
        "len": lambda: len(a or []),
        "flatten": lambda: [v for row in a for v in row],
        "distinct": lambda: list(
            dict.fromkeys(path(i, x["key"]) if "key" in x else i for i in a)
        ),
        "pick": lambda: {k: a[k] for k in x["keys"] if k in a},
    }[op]()


def checks(spec, ctx):
    for guard in spec.get("checks", []):
        require(evaluate(guard["test"], ctx), guard["message"], 409)


def grant(db, c, a, resource, action, owner=None, target_role=None):
    t = db.policy
    if t is None:
        return True
    tenant_query = select(t).where(t.c.tenant_id == a["tenant"])
    if not one(c, tenant_query.limit(1)):
        return True
    aliases = [resource, "*"]
    if resource in ("employees", "accounts", "requests", "workflows"):
        aliases.append(resource[:-1])
    entries = rows(
        c, tenant_query.where(t.c.resource.in_(aliases), t.c.action.in_([action, "*"]))
    )
    allowed = False
    for row in entries:
        if row["role"] not in (a["role"], "*"):
            continue
        rule = decode(row["spec"]) if "spec" in row else row
        if (
            rule.get("effect", "allow") != "allow"
            or rule.get("conditions")
            or rule.get("fields")
            or decode(rule.get("conditions_json"))
        ):
            return False
        if rule.get("pii") is False:
            return False
        if rule.get("target_roles") and target_role not in rule["target_roles"]:
            continue
        if (
            target_role
            and rule.get("protected_target_self") == target_role
            and owner != a["id"]
        ):
            continue
        scope = rule.get("scope", "tenant")
        allowed |= scope in ("tenant", "all") or (scope == "self" and owner == a["id"])
    return allowed
