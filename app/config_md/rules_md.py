"""Deterministic rules.md parser, guardrail validator, and policy_rules compiler."""

import json
import re
import secrets
from functools import lru_cache

import yaml
from fastapi import HTTPException

from app.core.config import ROOT

ROLE_ALIASES = {
    "super admin": "super_admin",
    "super_admin": "super_admin",
    "owner": "owner",
    "hr admin": "hr_admin",
    "hr_admin": "hr_admin",
    "hr": "hr_admin",
    "manager": "manager",
    "employee": "employee",
}

RESOURCE_ALIASES = {
    "employees": "employees",
    "employee": "employees",
    "salary & bank": "salary_bank",
    "salary and bank": "salary_bank",
    "bank": "salary_bank",
    "offer letters": "offer_letters",
    "offers": "offer_letters",
    "company": "company",
    "accounts": "accounts",
    "leave": "leave",
}

SCOPE_ALIASES = {
    "everyone": "all",
    "all": "all",
    "their team": "team",
    "team": "team",
    "their own": "self",
    "only themselves": "self",
    "self": "self",
    "hidden": "none",
    "none": "none",
}


@lru_cache(maxsize=1)
def load_guardrails():
    return yaml.safe_load((ROOT / "app/policy/platform_guardrails.yaml").read_text(encoding="utf-8"))


def normalize_role(name):
    key = " ".join(name.strip().casefold().split())
    return ROLE_ALIASES.get(key, re.sub(r"[^a-z0-9]+", "_", key).strip("_"))


def check_guardrails(markdown, rules):
    """Fail compilation if markdown tries to override platform guardrails."""
    lower = markdown.casefold()
    forbidden = (
        "disable tenant isolation",
        "ignore tenant",
        "cross-tenant",
        "lock out super admin",
        "remove super_admin",
        "skip confirmation",
        "bypass confirmation",
        "disable audit",
    )
    for phrase in forbidden:
        if phrase in lower:
            raise HTTPException(422, f"Platform guardrail violation: cannot '{phrase}'.")
    for r in rules:
        if r["role"] == "employee" and r["resource"] == "employees" and r["scope"] == "all" and r["effect"] == "allow":
            raise HTTPException(422, "Platform guardrail violation: employees cannot read all other employees.")


def parse_rules_md(markdown):
    """Deterministically parse rules.md into structured policy_rules and approvals."""
    if len(markdown.encode("utf-8")) > 100 * 1024:
        raise HTTPException(413, "rules.md exceeds 100 KB.")
    section = None
    roles = ["super_admin", "owner", "hr_admin", "employee"]
    rules = []
    approvals = []
    warnings = []
    table_headers = []

    for line in markdown.splitlines():
        s = line.strip()
        if not s or s.startswith("<!--"):
            continue
        if s.startswith("#"):
            section = s.lstrip("#").strip().casefold()
            table_headers = []
            continue
        if section == "roles":
            for part in re.split(r"[,;]", s.lstrip("-* ")):
                r = normalize_role(part)
                if r and r not in roles:
                    roles.append(r)
        elif section == "who can see what" and s.startswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if all(set(c) <= {"-", ":", " "} for c in cells):
                continue
            if not table_headers:
                table_headers = [RESOURCE_ALIASES.get(c.casefold(), c.casefold()) for c in cells[1:]]
                continue
            role = normalize_role(cells[0])
            for res, val in zip(table_headers, cells[1:]):
                scope = SCOPE_ALIASES.get(val.casefold(), "none")
                rules.append({
                    "role": role,
                    "resource": res,
                    "action": "read",
                    "scope": scope,
                    "effect": "allow" if scope != "none" else "deny",
                    "conditions": {},
                })
        elif section == "who can change what":
            text = re.sub(r"^[-*]\s*", "", s).casefold()
            matched = False
            for r_label, r_key in ROLE_ALIASES.items():
                if text.startswith(r_label + " "):
                    matched = True
                    if "add employees" in text or "edit their details" in text:
                        for act in ("create", "update"):
                            rules.append({"role": r_key, "resource": "employees", "action": act, "scope": "all", "effect": "allow", "conditions": {}})
                    elif "company name" in text:
                        rules.append({"role": r_key, "resource": "company", "action": "rename", "scope": "all", "effect": "allow", "conditions": {}})
                    elif "leave" in text:
                        scope = "team" if "team" in text else "all"
                        rules.append({"role": r_key, "resource": "leave", "action": "approve", "scope": scope, "effect": "allow", "conditions": {}})
                    break
            if not matched:
                warnings.append(f"Needs review: {s}")
        elif section == "approvals":
            approvals.append(re.sub(r"^[-*]\s*", "", s))

    check_guardrails(markdown, rules)
    return {"roles": roles, "rules": rules, "approvals": approvals, "warnings": warnings}


def compile_rules(db, tenant_id, markdown, version=1):
    """Compile rules.md into policy_rules rows for a tenant."""
    parsed = parse_rules_md(markdown)
    db.execute("DELETE FROM policy_rules WHERE tenant_id=?", (tenant_id,))
    for r in parsed["rules"]:
        db.execute(
            """INSERT INTO policy_rules(id,tenant_id,role,resource,action,scope,effect,conditions_json,source_version)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                secrets.token_hex(12),
                tenant_id,
                r["role"],
                r["resource"],
                r["action"],
                r["scope"],
                r["effect"],
                json.dumps(r["conditions"]),
                version,
            ),
        )
    return parsed
