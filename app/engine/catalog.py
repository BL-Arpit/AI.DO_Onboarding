"""Seed once from current SQL, then load the immutable published catalog."""

import json
import time

from app.engine.storage import encode, table_specs, version


def default_policy():
    from app.security.policy import EDIT_ROLES, FEATURE_ACTIONS, INVITE_ROLES, READ_ROLES

    result = []

    def add(role, resource, action, **spec):
        result.append(dict(role=role, resource=resource, action=action, **spec))

    for role, targets in READ_ROLES.items():
        add(
            role,
            "accounts",
            "read",
            target_roles=list(targets),
            default_self=True,
            scope="self" if role == "employee" else "tenant",
            pii=True,
        )
    for role, targets in EDIT_ROLES.items():
        if targets:
            add(
                role,
                "accounts",
                "update",
                target_roles=list(targets),
                default_self=True,
                protected_target_self="super_admin" if role == "super_admin" else None,
            )
    for action, roles in FEATURE_ACTIONS.items():
        for role in roles:
            add(
                role,
                "action:" + action,
                "execute",
                scope="self" if role == "employee" else "tenant",
                pii=True,
            )
    for role, targets in INVITE_ROLES.items():
        for target in targets:
            add(role, "action:invite." + target, "execute", pii=True)
    for role in READ_ROLES:
        for resource in ("catalog", "help"):
            add(role, resource, "read")
    for role in ("owner", "hr_admin", "employee"):
        add(role, "employees", "read", scope="self" if role == "employee" else "tenant", pii=True)
    for action in ("create", "update", "archive"):
        add("hr_admin", "employees", action, pii=True)
    add("super_admin", "configuration", "publish")
    add("super_admin", "action:company.rename", "execute")
    for role in ("owner", "hr_admin", "employee"):
        add(role, "requests", "read", scope="self" if role == "employee" else "tenant")
    for role in ("hr_admin", "employee"):
        add(
            role,
            "action:workflow.advance",
            "execute",
            scope="self" if role == "employee" else "tenant",
        )
    add("employee", "requests", "create")
    for role in ("super_admin", "owner", "hr_admin"):
        add(role, "jobs", "read")
    return result


def default_company(tenant, config):
    fields = [
        dict(
            id=f["key"],
            key=f["key"],
            label=f["label"],
            type=f["type"],
            required=f["required"],
            private=False,
            searchable=True,
            archived=False,
            storage=(
                "core" if f["key"] in {"name", "email", "phone", "client", "track"} else "metadata"
            ),
        )
        for f in config["fields"]
    ]
    requirements = [
        {
            "id": "government",
            "label": "Government documents",
            "minimum": config["government_minimum"],
            "types": config["government_types"],
        },
        {
            "id": "bank",
            "label": "Bank proof",
            "minimum": config["bank_minimum"],
            "types": config["bank_types"],
        },
    ]
    steps = [
        dict(id=s, label=s, owner="employee" if i == 0 else "hr_admin", due_days=0)
        for i, s in enumerate(config["stages"])
    ]
    return dict(
        name=config["name"],
        address="",
        fields=fields,
        documents=requirements,
        steps=steps,
        views=[
            {
                "id": "employees",
                "label": "Employee list",
                "entity": "employees",
                "columns": [f["key"] for f in fields],
                "auto_expand": True,
            }
        ],
        roles=list(__import__("app.security.policy", fromlist=["READ_ROLES"]).READ_ROLES),
        modules=["core_hr", "onboarding_offboarding", "offer_letter"],
        role_limits={"owner": 1},
    )


def seed(db, tenant):
    if version(db, tenant):
        return
    from app.repositories.database import PostgresConnection

    if isinstance(db, PostgresConnection) or not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    if version(db, tenant):
        return
    row = db.execute("SELECT * FROM tenants WHERE id=?", (tenant,)).fetchone()
    if not row:
        raise ValueError("Unknown tenant")
    config = {**json.loads(row["config"]), "name": row["name"]}
    company = default_company(tenant, config)
    policies = default_policy()
    from app.engine.documents import company_markdown, rules_markdown

    company_md, rules_md = company_markdown(company), rules_markdown(policies, company["roles"])
    compiled = {"company": company, "rules": policies, "notices": [], "questions": []}
    persist(db, tenant, company_md, rules_md, compiled, "seed", expected=0)
    from app.engine.actions import install

    install(db, tenant)


def persist(db, tenant, company_md, rules_md, compiled, actor, expected):
    current = version(db, tenant)
    if current != expected:
        from fastapi import HTTPException

        raise HTTPException(409, "Configuration changed. Review the new impact preview.")
    company, policies = compiled["company"], compiled["rules"]
    new_version = current + 1
    db.execute(
        "INSERT INTO config_versions VALUES(?,?,?,?,?,?,?)",
        (tenant, new_version, company_md, rules_md, encode(compiled), actor, time.time()),
    )
    # Row replacement is scoped to catalog tables, not employee values or uploaded documents.
    for table in (
        "meta_entities",
        "meta_views",
        "meta_workflows",
        "document_requirements",
        "policy_rules",
        "meta_relations",
    ):
        db.execute(f"DELETE FROM {table} WHERE tenant_id=?", (tenant,))
    db.execute("UPDATE meta_fields SET archived=1 WHERE tenant_id=?", (tenant,))
    entities = [
        {"id": "employees", "storage": "employees"},
        {"id": "accounts", "storage": "users"},
        {"id": "requests", "storage": "hr_requests"},
    ]
    for entity in entities:
        db.execute(
            "INSERT INTO meta_entities VALUES(?,?,?)", (tenant, entity["id"], encode(entity))
        )
    for position, field in enumerate(company["fields"]):
        field = {**field, "position": position}
        db.execute(
            "INSERT INTO meta_fields VALUES(?,'employees',?,?,?) ON CONFLICT(tenant_id,entity,id) DO UPDATE SET spec=excluded.spec,archived=excluded.archived",
            (tenant, field["id"], encode(field), int(field.get("archived", False))),
        )
    for field in (
        dict(
            id=k,
            key=k,
            label=k.title(),
            type="text",
            storage="core",
            private=k == "email",
            required=True,
        )
        for k in ("id", "name", "email", "role")
    ):
        db.execute(
            "INSERT INTO meta_fields VALUES(?,'accounts',?,?,0) ON CONFLICT(tenant_id,entity,id) DO UPDATE SET archived=0",
            (tenant, field["id"], encode(field)),
        )
    for view in company["views"]:
        db.execute("INSERT INTO meta_views VALUES(?,?,?)", (tenant, view["id"], encode(view)))
    workflow = {"id": "onboarding", "steps": company["steps"]}
    db.execute("INSERT INTO meta_workflows VALUES(?,?,?)", (tenant, "onboarding", encode(workflow)))
    for requirement in company["documents"]:
        db.execute(
            "INSERT INTO document_requirements VALUES(?,?,?)",
            (tenant, requirement["id"], encode(requirement)),
        )
    for i, rule in enumerate(policies):
        db.execute(
            "INSERT INTO policy_rules VALUES(?,?,?,?,?,?)",
            (tenant, str(i), rule["role"], rule["resource"], rule["action"], encode(rule)),
        )
    db.execute("UPDATE tenants SET name=? WHERE id=?", (company["name"], tenant))
    return new_version


def current(db, tenant):
    seed(db, tenant)
    row = db.execute(
        "SELECT * FROM config_versions WHERE tenant_id=? ORDER BY version DESC LIMIT 1", (tenant,)
    ).fetchone()
    return {
        "version": row["version"],
        "company_md": row["company_md"],
        "rules_md": row["rules_md"],
        **json.loads(row["compiled"]),
    }


def fields(db, tenant, entity="employees", archived=False):
    rows = db.execute(
        "SELECT spec,archived FROM meta_fields WHERE tenant_id=? AND entity=? ORDER BY id",
        (tenant, entity),
    )
    return sorted(
        [
            {**json.loads(r["spec"]), "archived": bool(r["archived"])}
            for r in rows
            if archived or not r["archived"]
        ],
        key=lambda f: f.get("position", 0),
    )


def describe(db, actor):
    from app.engine.policy import authorize, visible_fields

    authorize(db, actor, "catalog", "read")
    can_configure = bool(
        db.execute(
            "SELECT 1 FROM policy_rules WHERE tenant_id=? AND role=? AND resource='configuration' AND action='publish'",
            (actor["tenant_id"], actor["role"]),
        ).fetchone()
    )
    active_fields = fields(db, actor["tenant_id"])
    if not can_configure:
        try:
            active_fields = visible_fields(db, actor, "employees", active_fields)
        except Exception as exc:
            from fastapi import HTTPException

            if not isinstance(exc, HTTPException):
                raise
            active_fields = []
    available_views = table_specs(db, "meta_views", actor["tenant_id"])
    visible = {f["key"] for f in active_fields}
    available_views = [
        {**v, "columns": [c for c in v["columns"] if c in visible]} for v in available_views
    ]
    allowed_actions = []
    for row in db.execute(
        "SELECT spec FROM meta_actions WHERE tenant_id=? AND enabled=1", (actor["tenant_id"],)
    ):
        spec = json.loads(row["spec"])
        try:
            authorize(db, actor, spec["resource"], spec["permission"])
            allowed_actions.append(spec["id"])
        except Exception as exc:
            from fastapi import HTTPException

            if not isinstance(exc, HTTPException):
                raise
    return {
        "version": version(db, actor["tenant_id"]),
        "entities": table_specs(db, "meta_entities", actor["tenant_id"]),
        "fields": active_fields,
        "can_configure": can_configure,
        "actions": allowed_actions,
        "documents": table_specs(db, "document_requirements", actor["tenant_id"]),
        "workflows": table_specs(db, "meta_workflows", actor["tenant_id"]),
        "views": available_views,
    }
