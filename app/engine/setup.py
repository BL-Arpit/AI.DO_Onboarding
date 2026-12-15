"""Atomic company setup as a normal reviewed registry action."""

import secrets
import time

from fastapi import HTTPException

from app.core.auth import hasher
from app.engine import catalog, jobs
from app.engine.actions import Action, register
from app.engine.modules import TEXT, schema
from app.schemas.employee import EmployeeInput


def preview(db, actor, payload):
    if actor["tenant_id"] != "default":
        raise HTTPException(409, "This account already belongs to a company.")
    name = " ".join(payload["name"].split())
    owner_name = EmployeeInput.name_clean(payload["owner_name"])
    email = EmployeeInput.email_clean(payload["owner_email"])
    if not name:
        raise HTTPException(422, "Enter the company name.")
    if db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone():
        raise HTTPException(409, "An account already uses the owner email.")
    return {
        "count": 2,
        "sample": [{"name": name, "owner_name": owner_name, "email": email}],
        "versions": [],
        "changes": "Register company, assign its owner and queue an invitation.",
    }


def execute(db, actor, payload, idem):
    preview(db, actor, payload)
    from app.services.tenant_metadata import DEFAULT_CONFIG, TenantSchema, create_tenant

    tid = create_tenant(
        db,
        " ".join(payload["name"].split()),
        TenantSchema.model_validate(DEFAULT_CONFIG),
        actor["id"],
    )
    db.execute(
        "UPDATE users SET tenant_id=?,account_version=account_version+1 WHERE id=? AND tenant_id=?",
        (tid, actor["id"], "default"),
    )
    uid = secrets.token_hex(16)
    db.execute(
        "INSERT INTO users(id,email,name,role,password,must_change,temp_expires,tenant_id) VALUES(?,?,?,'owner',?,1,?,?)",
        (
            uid,
            EmployeeInput.email_clean(payload["owner_email"]),
            EmployeeInput.name_clean(payload["owner_name"]),
            hasher.hash(secrets.token_urlsafe(32)),
            time.time() + 86400,
            tid,
        ),
    )
    from app.engine.delivery import prepare_user

    prepare_user(db, uid)
    catalog.seed(db, tid)
    job = jobs.enqueue(
        db,
        tid,
        "invitation",
        {
            "user_id": uid,
            "inviter": actor["id"],
            "plan": idem.split(":")[0],
            "plan_tenant": actor["tenant_id"],
        },
        idem + ":owner-invite",
    )
    return {
        "tenant_id": tid,
        "owner_id": uid,
        "name": payload["name"],
        "invitation": {"status": "queued", "job_id": job},
    }


def install():
    register(
        Action(
            "company.setup",
            schema(
                {
                    "name": {**TEXT, "maxLength": 160},
                    "owner_name": {**TEXT, "maxLength": 120},
                    "owner_email": TEXT,
                },
                ["name", "owner_name", "owner_email"],
            ),
            "action:company.setup",
            "execute",
            preview,
            execute,
        )
    )
