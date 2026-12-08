"""Account domain actions registered as data, using the shared policy/confirmation pipeline."""

import hashlib
import secrets
import time

from fastapi import HTTPException

from app.core.auth import hasher
from app.engine import catalog, jobs
from app.engine.actions import Action, register
from app.engine.modules import TEXT, schema
from app.engine.policy import authorize
from app.engine.storage import encode
from app.schemas.employee import EmployeeInput


def invite_preview(db, actor, payload, role):
    name, email = EmployeeInput.name_clean(payload["name"]), EmployeeInput.email_clean(
        payload["email"]
    )
    if db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone():
        raise HTTPException(409, "An account already uses that email.")
    maximum = catalog.current(db, actor["tenant_id"])["company"].get("role_limits", {}).get(role)
    if (
        maximum
        and db.execute(
            "SELECT count(*) AS n FROM users WHERE tenant_id=? AND role=?",
            (actor["tenant_id"], role),
        ).fetchone()["n"]
        >= maximum
    ):
        raise HTTPException(409, "This company already has its owner.")
    return {"count": 1, "sample": [{"name": name, "email": email, "role": role}], "versions": []}


def invite(db, actor, payload, idem, role):
    invite_preview(db, actor, payload, role)
    uid = secrets.token_hex(16)
    db.execute(
        "INSERT INTO users(id,email,name,role,password,must_change,temp_expires,tenant_id) VALUES(?,?,?,?,?,1,?,?)",
        (
            uid,
            EmployeeInput.email_clean(payload["email"]),
            EmployeeInput.name_clean(payload["name"]),
            role,
            hasher.hash(secrets.token_urlsafe(32)),
            time.time() + 86400,
            actor["tenant_id"],
        ),
    )
    from app.engine.delivery import prepare_user

    prepare_user(db, uid)
    job = jobs.enqueue(
        db,
        actor["tenant_id"],
        "invitation",
        {"user_id": uid, "inviter": actor["id"], "plan": idem.split(":")[0]},
        idem + ":invite",
    )
    return {"id": uid, "invitation": {"status": "queued", "job_id": job}}


def update_preview(db, actor, payload):
    row = db.execute(
        "SELECT * FROM users WHERE tenant_id=? AND id=?", (actor["tenant_id"], payload["id"])
    ).fetchone()
    if not row:
        raise HTTPException(404, "Account unavailable.")
    authorize(db, actor, "accounts", "update", dict(row))
    changes = payload["changes"]
    if not changes or set(changes) - {"name", "email", "phone"}:
        raise HTTPException(422, "Edit a contact field only.")
    if (
        "phone" in changes
        and not db.execute(
            "SELECT id FROM employees WHERE tenant_id=? AND user_id=?",
            (actor["tenant_id"], row["id"]),
        ).fetchone()
    ):
        raise HTTPException(422, "This account has no employee phone detail to edit.")
    for key, value in changes.items():
        getattr(EmployeeInput, key + "_clean")(value)
    if (
        "email" in changes
        and db.execute(
            "SELECT id FROM users WHERE email=? AND id<>?",
            (EmployeeInput.email_clean(changes["email"]), row["id"]),
        ).fetchone()
    ):
        raise HTTPException(409, "An account already uses that email.")
    fingerprint = hashlib.sha256(
        encode({k: row[k] for k in ("name", "email", "role", "disabled")}).encode()
    ).hexdigest()
    return {
        "count": 1,
        "sample": [{"id": row["id"], "name": row["name"]}],
        "versions": [{"entity": "accounts", "id": row["id"], "version": fingerprint}],
    }


def update(db, actor, payload, idem):
    update_preview(db, actor, payload)
    values = {
        key: getattr(EmployeeInput, key + "_clean")(value)
        for key, value in payload["changes"].items()
    }
    old = db.execute(
        "SELECT * FROM users WHERE tenant_id=? AND id=?", (actor["tenant_id"], payload["id"])
    ).fetchone()
    db.execute(
        "UPDATE users SET name=?,email=?,account_version=account_version+1 WHERE tenant_id=? AND id=?",
        (
            values.get("name", old["name"]),
            values.get("email", old["email"]),
            actor["tenant_id"],
            old["id"],
        ),
    )
    keys = [key for key in ("name", "email", "phone") if key in values]
    assignments = ",".join(key + "=?" for key in keys)
    db.execute(
        "UPDATE employees SET "
        + assignments
        + ",verification='{}',status=CASE WHEN status='submitted' THEN 'draft' ELSE status END,version=version+1 WHERE tenant_id=? AND user_id=?",
        tuple(values[key] for key in keys) + (actor["tenant_id"], old["id"]),
    )
    if "email" in values:
        db.execute("DELETE FROM auth_sessions WHERE user_id=?", (old["id"],))
    return {"id": old["id"], "changed": list(values)}


def install(db, tenant):
    from functools import partial

    roles = {
        row["resource"].removeprefix("action:invite.")
        for row in db.execute("SELECT resource FROM policy_rules WHERE tenant_id=?", (tenant,))
        if row["resource"].startswith("action:invite.")
    }
    for role in sorted(roles - {"employee"}):
        register(
            Action(
                "invite." + role,
                schema({"name": TEXT, "email": TEXT}, ["name", "email"]),
                "action:invite." + role,
                "execute",
                partial(invite_preview, role=role),
                partial(invite, role=role),
            )
        )
    register(
        Action(
            "account.update",
            schema(
                {
                    "id": TEXT,
                    "changes": {
                        **schema(
                            {
                                "name": {**TEXT, "maxLength": 120},
                                "email": TEXT,
                                "phone": {**TEXT, "maxLength": 30},
                            },
                            [],
                        ),
                        "minProperties": 1,
                    },
                },
                ["id", "changes"],
            ),
            "accounts",
            "update",
            update_preview,
            update,
        )
    )
