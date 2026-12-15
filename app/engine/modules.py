"""Module/action registration. Agent code never imports route modules."""

import json
import secrets
import time

from fastapi import HTTPException

from app.engine import catalog, configuration, jobs, workflows
from app.engine.actions import PROJECTED, Action, register
from app.engine.policy import authorize, visible_fields
from app.engine.storage import encode


def schema(properties, required):
    definitions = {}
    properties = {k: dict(v) for k, v in properties.items()}
    for value in properties.values():
        definitions.update(value.pop("$defs", {}))
    result = {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }
    if definitions:
        result["$defs"] = definitions
    return result


TEXT = {"type": "string", "minLength": 1, "maxLength": 254}
OBJECT = {"type": "object", "maxProperties": 100}
VERSION = {"type": "integer", "minimum": 1}


def person(db, actor, identifier, action="read"):
    if identifier in PROJECTED.get():
        row = dict(PROJECTED.get()[identifier])
        authorize(db, actor, "employees", action, row)
        return row
    row = db.execute(
        "SELECT * FROM employees WHERE tenant_id=? AND id=? AND deleted_at IS NULL",
        (actor["tenant_id"], identifier),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Employee unavailable.")
    authorize(db, actor, "employees", action, dict(row))
    return dict(row)


def validate_values(db, actor, changes, required=False):
    fields = {
        f["key"]: f
        for f in visible_fields(
            db,
            actor,
            "employees",
            catalog.fields(db, actor["tenant_id"]),
            action="create" if required else "update",
        )
    }
    if set(changes) - set(fields):
        raise HTTPException(422, "An edited detail is unknown or archived.")
    values = {}
    for key, value in changes.items():
        try:
            values[key] = configuration.typed(value, fields[key])
            if fields[key]["required"] and values[key] in (None, ""):
                raise ValueError("This required detail needs a value")
            if key in {"name", "email", "phone"} and values[key] not in (None, ""):
                from app.schemas.employee import EmployeeInput

                values[key] = getattr(EmployeeInput, key + "_clean")(str(values[key]))
                if len(values[key]) > {"name": 120, "email": 254, "phone": 30}[key]:
                    raise ValueError("This contact detail is too long")
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, {"field": key, "error": str(exc)}) from None
    if required:
        missing = [k for k, f in fields.items() if f["required"] and values.get(k) in (None, "")]
        if missing:
            raise HTTPException(422, {"missing": missing})
    return values


def create_preview(db, actor, payload):
    values = validate_values(db, actor, payload["values"], required=True)
    if db.execute("SELECT id FROM users WHERE email=?", (values.get("email"),)).fetchone():
        raise HTTPException(409, "An account already uses that email.")
    if any(row.get("email") == values.get("email") for row in PROJECTED.get().values()):
        raise HTTPException(409, "Two plan steps create the same email account.")
    identifier = "planned:" + secrets.token_hex(8)
    projected = {
        "id": identifier,
        "user_id": "planned:user",
        "tenant_id": actor["tenant_id"],
        "version": 1,
        "deleted_at": None,
        "status_reason": None,
        "status": "draft",
        "metadata": "{}",
        **values,
    }
    return {
        "count": 1,
        "sample": [values],
        "changes": "create_employee_and_queue_invitation",
        "versions": [],
        "result_preview": {"id": identifier, "version": 1},
        "projected_records": [projected],
    }


def compensate_create(db, actor, result, idem):
    row = db.execute(
        "SELECT * FROM employees WHERE tenant_id=? AND id=? AND created_by=?",
        (actor["tenant_id"], result["id"], actor["id"]),
    ).fetchone()
    if not row or row["version"] != 1:
        raise HTTPException(409, "Created employee changed; review compensation manually.")
    db.execute(
        "UPDATE employees SET deleted_at=?,version=version+1 WHERE tenant_id=? AND id=?",
        (time.time(), actor["tenant_id"], result["id"]),
    )
    db.execute(
        "UPDATE users SET disabled=1 WHERE tenant_id=? AND id=?",
        (actor["tenant_id"], result["user_id"]),
    )
    db.execute(
        "UPDATE jobs SET status='cancelled' WHERE tenant_id=? AND id=? AND status='pending'",
        (actor["tenant_id"], result["invitation"]["job_id"]),
    )
    return {"id": result["id"], "archived": True, "data_retained": True}


def create_employee(db, actor, payload, idem):
    from app.core.auth import hasher

    values = validate_values(db, actor, payload["values"], required=True)
    from app.schemas.employee import EmployeeInput

    name, email = (
        EmployeeInput.name_clean(values["name"]),
        EmployeeInput.email_clean(values["email"]),
    )
    uid, eid = secrets.token_hex(16), secrets.token_hex(12)
    db.execute(
        "INSERT INTO users(id,email,name,role,password,must_change,temp_expires,tenant_id) VALUES(?,?,?,'employee',?,1,?,?)",
        (
            uid,
            email,
            name,
            hasher.hash(secrets.token_urlsafe(32)),
            time.time() + 86400,
            actor["tenant_id"],
        ),
    )
    metadata = {
        k: v for k, v in values.items() if k not in {"name", "email", "phone", "client", "track"}
    }
    db.execute(
        "INSERT INTO employees(id,user_id,created_by,name,email,phone,client,track,status,tenant_id,metadata) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (
            eid,
            uid,
            actor["id"],
            name,
            email,
            values.get("phone") or "",
            values.get("client") or "",
            values.get("track") or "onboard",
            "draft",
            actor["tenant_id"],
            encode(metadata),
        ),
    )
    from app.services.employment import pending

    pending(db, "users", uid, actor["id"])
    pending(db, "employees", eid, actor["id"])
    from app.engine.delivery import prepare_user

    prepare_user(db, uid)
    workflows.history(db, actor, "employees", eid, values)
    job = jobs.enqueue(
        db,
        actor["tenant_id"],
        "invitation",
        {"user_id": uid, "inviter": actor["id"], "plan": idem.split(":")[0]},
        idem + ":invite",
    )
    jobs.emit(db, actor, "employee.created", {"record_id": eid, "actor": actor["id"]}, idem)
    return {
        "id": eid,
        "user_id": uid,
        "version": 1,
        "invitation": {"status": "queued", "job_id": job},
    }


def update_preview(db, actor, payload):
    row = person(db, actor, payload["id"], "update")
    if row["version"] != payload["version"]:
        raise HTTPException(409, "Employee changed.")
    values = validate_values(db, actor, payload["changes"])
    email = values.get("email")
    if (
        email
        and db.execute(
            "SELECT id FROM users WHERE email=? AND id<>?", (email, row["user_id"] or "")
        ).fetchone()
    ):
        raise HTTPException(409, "An account already uses that email.")
    return {
        "count": 1,
        "sample": [{"id": row["id"], "name": row["name"]}],
        "changes": payload["changes"],
        "versions": [{"entity": "employees", "id": row["id"], "version": row["version"]}],
    }


def update_employee(db, actor, payload, idem):
    row = person(db, actor, payload["id"], "update")
    if row["version"] != payload["version"]:
        raise HTTPException(409, "Employee changed.")
    changes = validate_values(db, actor, payload["changes"])
    metadata = {
        **json.loads(row["metadata"]),
        **{
            k: v
            for k, v in changes.items()
            if k not in {"name", "email", "phone", "client", "track"}
        },
    }
    merged = {**row, **changes}
    db.execute(
        "UPDATE employees SET name=?,email=?,phone=?,client=?,track=?,metadata=?,verification=CASE WHEN ? THEN '{}' ELSE verification END,version=version+1 WHERE tenant_id=? AND id=? AND version=?",
        (
            merged["name"],
            merged["email"],
            merged["phone"],
            merged["client"],
            merged["track"],
            encode(metadata),
            "name" in changes,
            actor["tenant_id"],
            row["id"],
            payload["version"],
        ),
    )
    if row["user_id"]:
        db.execute(
            "UPDATE users SET name=?,email=?,account_version=account_version+1 WHERE tenant_id=? AND id=?",
            (merged["name"], merged["email"], actor["tenant_id"], row["user_id"]),
        )
        if merged["email"] != row["email"]:
            db.execute("DELETE FROM auth_sessions WHERE user_id=?", (row["user_id"],))
    if "manager_id" in changes:
        workflows.set_manager(db, actor, row["id"], changes["manager_id"])
    workflows.history(
        db,
        actor,
        "employees",
        row["id"],
        {**metadata, **{k: merged[k] for k in ("name", "email", "phone", "status")}},
    )
    return {"id": row["id"], "version": row["version"] + 1, "changed": list(changes)}


def archive_preview(db, actor, payload):
    row = person(db, actor, payload["id"], "archive")
    return {
        "count": 1,
        "sample": [{"id": row["id"], "name": row["name"]}],
        "versions": [{"entity": "employees", "id": row["id"], "version": row["version"]}],
    }


def archive(db, actor, payload, idem):
    row = person(db, actor, payload["id"], "archive")
    if row["version"] != payload["version"]:
        raise HTTPException(409, "Employee changed.")
    now = time.time()
    db.execute(
        "UPDATE employees SET deleted_at=?,employment_status='inactive',status_reason='offboarded',status_changed_at=?,status_changed_by=?,version=version+1 WHERE tenant_id=? AND id=?",
        (now, now, actor["id"], actor["tenant_id"], row["id"]),
    )
    if row["user_id"]:
        db.execute(
            "UPDATE users SET employment_status='inactive',status_reason='offboarded',status_changed_at=?,status_changed_by=?,account_version=account_version+1 WHERE tenant_id=? AND id=?",
            (now, actor["id"], actor["tenant_id"], row["user_id"]),
        )
        db.execute("DELETE FROM auth_sessions WHERE user_id=?", (row["user_id"],))
    return {"id": row["id"], "archived": True}


def restore_preview(db, actor, payload):
    row = db.execute(
        "SELECT * FROM employees WHERE tenant_id=? AND id=? AND deleted_at IS NOT NULL",
        (actor["tenant_id"], payload["id"]),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Archived employee unavailable.")
    authorize(db, actor, "employees", "restore", dict(row))
    if row["version"] != payload["version"]:
        raise HTTPException(409, "Employee changed.")
    return {
        "count": 1,
        "sample": [
            {
                "id": row["id"],
                "name": row["name"],
                "changes": "Restore record for onboarding review",
            }
        ],
        "versions": [{"entity": "employees", "id": row["id"], "version": row["version"]}],
    }


def restore(db, actor, payload, idem):
    restore_preview(db, actor, payload)
    row = db.execute(
        "SELECT user_id FROM employees WHERE tenant_id=? AND id=?",
        (actor["tenant_id"], payload["id"]),
    ).fetchone()
    db.execute(
        "UPDATE employees SET deleted_at=NULL,status='draft',employment_status='inactive',status_reason='pending_verification',verification='{}',version=version+1 WHERE tenant_id=? AND id=?",
        (actor["tenant_id"], payload["id"]),
    )
    if row["user_id"]:
        db.execute(
            "UPDATE users SET employment_status='inactive',status_reason='pending_verification',account_version=account_version+1 WHERE tenant_id=? AND id=?",
            (actor["tenant_id"], row["user_id"]),
        )
        db.execute("DELETE FROM auth_sessions WHERE user_id=?", (row["user_id"],))
    return {"id": payload["id"], "restored": True, "employment_status": "inactive"}


def offer_preview(db, actor, payload):
    from app.services import offer_letters

    row = (
        person(db, actor, payload["employee_id"])
        if payload["employee_id"] in PROJECTED.get()
        else offer_letters.target(db, actor, payload["employee_id"], "offer.generate")
    )
    if row["version"] != payload["employee_version"]:
        raise HTTPException(409, "Employee changed.")
    offer_letters.context(
        db, actor, row, offer_letters.Terms.model_validate(payload["terms"]), "PREVIEW"
    )
    return {
        "count": 1,
        "sample": [{"id": row["id"], "name": row["name"]}],
        "versions": [{"entity": "employees", "id": row["id"], "version": row["version"]}],
    }


def offer_generate(db, actor, payload, idem):
    from app.services.offer_letters import generate

    return generate(db, actor, payload)


def config_preview(db, actor, payload):
    result = configuration.preview(
        db,
        actor,
        payload["company_md"],
        payload["rules_md"],
        payload.get("resolutions"),
        payload.get("step_mapping"),
    )
    if result["errors"] or result["compiled"]["questions"]:
        raise HTTPException(
            422, {"errors": result["errors"], "questions": result["compiled"]["questions"]}
        )
    return {
        "count": len(result["impact"]["added"])
        + len(result["impact"]["removed"])
        + len(result["impact"]["renamed"]),
        "sample": [],
        "impact": result["impact"],
        "versions": [],
    }


def rename_preview(db, actor, payload):
    row = db.execute(
        "SELECT name,version FROM tenants WHERE id=?", (actor["tenant_id"],)
    ).fetchone()
    if actor["tenant_id"] == "default":
        raise HTTPException(409, "Register a company first.")
    return {
        "count": 1,
        "sample": [{"before": row["name"], "after": payload["name"]}],
        "versions": [],
    }


def rename(db, actor, payload, idem):
    from app.engine.documents import company_markdown

    current = catalog.current(db, actor["tenant_id"])
    company = current["company"]
    company["name"] = payload["name"]
    return configuration.publish(
        db,
        actor,
        {
            "company_md": company_markdown(company),
            "rules_md": current["rules_md"],
            "expected_version": current["version"],
        },
    )


def workflow_preview(db, actor, payload):
    row = person(db, actor, payload["record_id"], "create")
    definition = workflows.definition(db, actor["tenant_id"], payload["workflow"])
    if not definition["steps"]:
        raise HTTPException(422, "Workflow has no steps.")
    return {
        "count": 1,
        "sample": [{"id": row["id"]}],
        "versions": [{"entity": "employees", "id": row["id"], "version": row["version"]}],
    }


def load():
    register(
        Action(
            "employee.restore",
            schema({"id": TEXT, "version": VERSION}, ["id", "version"]),
            "employees",
            "restore",
            restore_preview,
            restore,
        )
    )
    register(
        Action(
            "employee.create",
            schema({"values": OBJECT}, ["values"]),
            "employees",
            "create",
            create_preview,
            create_employee,
            compensate_create,
        )
    )
    register(
        Action(
            "employee.update",
            schema(
                {"id": TEXT, "version": VERSION, "changes": OBJECT}, ["id", "version", "changes"]
            ),
            "employees",
            "update",
            update_preview,
            update_employee,
        )
    )
    register(
        Action(
            "employee.archive",
            schema({"id": TEXT, "version": VERSION}, ["id", "version"]),
            "employees",
            "archive",
            archive_preview,
            archive,
        )
    )
    register(
        Action(
            "configuration.publish",
            schema(
                {
                    "company_md": {"type": "string", "maxLength": 100000},
                    "rules_md": {"type": "string", "maxLength": 100000},
                    "expected_version": {"type": "integer", "minimum": 0},
                    "resolutions": OBJECT,
                    "step_mapping": OBJECT,
                },
                ["company_md", "rules_md", "expected_version"],
            ),
            "configuration",
            "publish",
            config_preview,
            lambda db, actor, payload, idem: configuration.publish(db, actor, payload),
        )
    )
    register(
        Action(
            "company.rename",
            schema({"name": {"type": "string", "minLength": 1, "maxLength": 160}}, ["name"]),
            "action:company.rename",
            "execute",
            rename_preview,
            rename,
        )
    )
    register(
        Action(
            "workflow.start",
            schema({"workflow": TEXT, "record_id": TEXT}, ["workflow", "record_id"]),
            "employees",
            "create",
            workflow_preview,
            workflows.start,
        )
    )
    register(
        Action(
            "workflow.advance",
            schema({"id": TEXT, "version": VERSION}, ["id", "version"]),
            "action:workflow.advance",
            "execute",
            lambda db, actor, p: {
                "count": 1,
                "sample": [p],
                "versions": [{"entity": "workflow", "id": p["id"], "version": p["version"]}],
            },
            workflows.advance,
        )
    )
    from app.services.offer_letters import Terms

    register(
        Action(
            "offer.generate",
            schema(
                {
                    "employee_id": TEXT,
                    "employee_version": VERSION,
                    "terms": Terms.model_json_schema(),
                },
                ["employee_id", "employee_version", "terms"],
            ),
            "action:offer.generate",
            "execute",
            offer_preview,
            offer_generate,
        )
    )
