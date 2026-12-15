"""Compiled rules are the runtime authority; immutable tenant/identity checks wrap them."""

import json
from pathlib import Path

import yaml
from fastapi import HTTPException

from app.engine.storage import audit

GUARDRAILS = yaml.safe_load(
    (Path(__file__).parents[1] / "policy/platform_guardrails.yaml").read_text()
)


def rules(db, actor, resource, action):
    if actor.get("must_change"):
        raise HTTPException(403, "Change your temporary password first.")
    return [
        json.loads(r["spec"])
        for r in db.execute(
            "SELECT spec FROM policy_rules WHERE tenant_id=? AND role=? AND resource=? AND action=?",
            (actor["tenant_id"], actor["role"], resource, action),
        )
    ]


def authorize(db, actor, resource, action, target=None):
    if resource == "action:company.setup" and actor["tenant_id"] != "default":
        raise HTTPException(403, "Company setup is already complete.")
    allowed = rules(db, actor, resource, action)
    if not allowed:
        raise HTTPException(403, "The compiled policy does not allow this action.")
    if target is not None:
        if target.get("tenant_id") != actor["tenant_id"]:
            raise HTTPException(404, "Resource unavailable.")
        if (
            resource == "accounts"
            and action != "read"
            and target.get("role") == "super_admin"
            and target.get("id") != actor["id"]
        ):
            raise HTTPException(404, "Resource unavailable.")
        matched = []
        for rule in allowed:
            if (
                actor["tenant_id"] == "default"
                and rule.get("default_self")
                and target.get("id") != actor["id"]
            ):
                continue
            if rule.get("target_roles") and target.get("role") not in rule["target_roles"]:
                continue
            scope = rule.get("scope", "tenant")
            identity = target.get("user_id") or target.get("id")
            if scope == "self" and identity != actor["id"]:
                continue
            if scope == "team" and target.get("id") not in team(db, actor):
                continue
            protected = rule.get("protected_target_self")
            if protected and target.get("role") == protected and target.get("id") != actor["id"]:
                continue
            matched.append(rule)
        if not matched:
            raise HTTPException(404, "Resource unavailable.")
        return matched
    return allowed


def team(db, actor):
    owner = db.execute(
        "SELECT id FROM employees WHERE tenant_id=? AND user_id=?",
        (actor["tenant_id"], actor["id"]),
    ).fetchone()
    if not owner:
        return []
    return [
        r["employee_id"]
        for r in db.execute(
            "WITH RECURSIVE reports(employee_id) AS (SELECT employee_id FROM org_positions WHERE tenant_id=? AND manager_id=? UNION SELECT p.employee_id FROM org_positions p JOIN reports r ON p.manager_id=r.employee_id WHERE p.tenant_id=?) SELECT employee_id FROM reports",
            (actor["tenant_id"], owner["id"], actor["tenant_id"]),
        )
    ]


def visible_fields(db, actor, resource, fields, action="read", target=None):
    permits = authorize(db, actor, resource, action, target)
    visible = []
    for field in fields:
        if field.get("archived"):
            continue
        grants = [
            r
            for r in permits
            if (not r.get("fields") or field["key"] in r["fields"])
            and field["key"] not in r.get("hidden_fields", [])
        ]
        if field.get("private"):
            grants = [r for r in grants if r.get("pii") or field["key"] in r.get("fields", [])]
        if grants:
            visible.append(field)
    return visible


def pii_audit(db, actor, entity, fields, count):
    private = [
        f["key"] for f in fields if f.get("private") or f["key"] in {"name", "email", "phone"}
    ]
    if private:
        audit(db, actor, "pii.read", entity, {"fields": private, "count": count})
