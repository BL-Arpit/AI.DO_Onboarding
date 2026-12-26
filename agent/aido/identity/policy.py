"""Evaluate trusted blueprint expressions and enforce tenant, role and ownership rules."""

import re, unicodedata
from jsonschema import Draft202012Validator, FormatChecker
from sqlalchemy import select
from fastapi import HTTPException
from aido.storage.database import config, decode, require, rows
import os, time
from aido.observability import telemetry as obs

bindings = config("legacy-bindings")


def validate(schema, data):
    """Reject the first input that violates the supplied JSON schema."""
    err = next(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(data),
        None,
    )
    if err:
        raise HTTPException(422, err.message[:200])


def path(obj, key):
    """Follow a dotted dictionary path and return None when a component is missing."""
    for part in key.split("."):
        obj = obj.get(part) if isinstance(obj, dict) else None
    return obj


def evaluate(x, ctx):
    """Interpret trusted blueprint expressions against the current operation context."""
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
            """Evaluate the nested expression with the current collection item bound."""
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
    """Enforce configured business checks and surface the first failure."""
    for guard in spec.get("checks", []):
        require(evaluate(guard["test"], ctx), guard["message"], 409)


def grant(db, c, a, resource, action, owner=None, target_role=None):
    """Evaluate role, resource and ownership rules using a transaction-scoped policy snapshot."""
    t = db.policy
    # Hold only this transaction's tenant policy, never cache across pooled requests.
    tx = c.get_transaction()
    cached = getattr(c, "_policy_snapshot", None)
    if not cached or cached[:2] != (tx, a["tenant"]):
        entries = (
            [] if t is None else rows(c, select(t).where(t.c.tenant_id == a["tenant"]))
        )
        c._policy_snapshot = (c.get_transaction(), a["tenant"], entries)
    else:
        entries = cached[2]
    if not entries:
        obs.annotate(
            policy_missing=True, policy_resource=resource, policy_action=action
        )
        deadline = int(os.getenv("POLICY_ENFORCE_AT", "0"))
        return os.getenv("POLICY_MODE", "shadow") == "shadow" and (
            not deadline or time.time() < deadline
        )
    aliases = [resource, "*"]
    if resource in ("employees", "accounts", "requests", "workflows"):
        aliases.append(resource[:-1])
    allowed = False
    for row in entries:
        if row["resource"] not in aliases or row["action"] not in (action, "*"):
            continue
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
