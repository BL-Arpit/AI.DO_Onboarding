"""Catalog state machines, due tasks, effective dating and reporting-tree checks."""

import json
import secrets
import time

from fastapi import HTTPException

from app.engine.jobs import emit
from app.engine.policy import authorize
from app.engine.storage import encode, table_specs


def definition(db, tenant, name):
    row = db.execute(
        "SELECT spec FROM meta_workflows WHERE tenant_id=? AND id=?", (tenant, name)
    ).fetchone()
    if not row:
        raise HTTPException(404, "Workflow unavailable.")
    return json.loads(row["spec"])


def task(db, actor, instance, step):
    identifier = secrets.token_hex(16)
    due = time.time() + step.get("due_days", 0) * 86400 if step.get("due_days") else None
    db.execute(
        "INSERT INTO workflow_tasks VALUES(?,?,?,?,?,?,?)",
        (actor["tenant_id"], identifier, instance, step["owner"], "open", due, encode(step)),
    )


def start(db, actor, payload, idem):
    from app.engine.modules import person

    person(db, actor, payload["record_id"], "create")
    workflow = definition(db, actor["tenant_id"], payload.get("workflow", "onboarding"))
    if not workflow["steps"]:
        raise HTTPException(422, "Workflow has no steps.")
    existing = db.execute(
        "SELECT id FROM workflow_instances WHERE tenant_id=? AND workflow_id=? AND record_id=?",
        (actor["tenant_id"], workflow["id"], payload["record_id"]),
    ).fetchone()
    if existing:
        return {"id": existing["id"], "existing": True}
    identifier = secrets.token_hex(16)
    db.execute(
        "INSERT INTO workflow_instances VALUES(?,?,?,?,?,1)",
        (
            actor["tenant_id"],
            identifier,
            workflow["id"],
            payload["record_id"],
            workflow["steps"][0]["id"],
        ),
    )
    task(db, actor, identifier, workflow["steps"][0])
    return {"id": identifier, "state": workflow["steps"][0]["id"], "version": 1}


def advance(db, actor, payload, idem):
    row = db.execute(
        "SELECT * FROM workflow_instances WHERE tenant_id=? AND id=?",
        (actor["tenant_id"], payload["id"]),
    ).fetchone()
    if not row or row["version"] != payload["version"]:
        raise HTTPException(409, "Workflow changed or is unavailable.")
    employee = db.execute(
        "SELECT * FROM employees WHERE tenant_id=? AND id=? AND deleted_at IS NULL",
        (actor["tenant_id"], row["record_id"]),
    ).fetchone()
    if not employee:
        raise HTTPException(404, "Employee unavailable.")
    authorize(db, actor, "employees", "read", dict(employee))
    steps = definition(db, actor["tenant_id"], row["workflow_id"])["steps"]
    index = next((i for i, step in enumerate(steps) if step["id"] == row["state"]), None)
    if index is None or index + 1 >= len(steps):
        raise HTTPException(409, "Workflow has no next step.")
    current = steps[index]
    if actor["role"] != current["owner"]:
        raise HTTPException(403, "This step belongs to another role.")
    if current.get("requires_documents"):
        uploaded = {
            r["kind"]
            for r in db.execute(
                "SELECT d.kind FROM documents d JOIN employees e ON e.id=d.employee_id WHERE e.tenant_id=? AND e.id=? AND e.deleted_at IS NULL",
                (actor["tenant_id"], row["record_id"]),
            )
        }
        requirements = table_specs(db, "document_requirements", actor["tenant_id"])
        if any(
            len(uploaded & set(requirement["types"])) < requirement["minimum"]
            for requirement in requirements
        ):
            raise HTTPException(409, "Complete the document checklist first.")
    db.execute(
        "UPDATE workflow_instances SET state=?,version=version+1 WHERE tenant_id=? AND id=?",
        (steps[index + 1]["id"], actor["tenant_id"], row["id"]),
    )
    db.execute(
        "UPDATE workflow_tasks SET state='completed' WHERE tenant_id=? AND instance_id=? AND state='open'",
        (actor["tenant_id"], row["id"]),
    )
    task(db, actor, row["id"], steps[index + 1])
    emit(
        db,
        actor,
        "workflow.advanced",
        {"record_id": row["record_id"], "state": steps[index + 1]["id"], "actor": actor["id"]},
        idem,
    )
    return {"id": row["id"], "state": steps[index + 1]["id"], "version": row["version"] + 1}


def history(db, actor, entity, record_id, data):
    now = time.time()
    db.execute(
        "UPDATE record_history SET valid_to=? WHERE tenant_id=? AND entity=? AND record_id=? AND valid_to IS NULL",
        (now, actor["tenant_id"], entity, record_id),
    )
    db.execute(
        "INSERT INTO record_history VALUES(?,?,?,?,?,NULL,?,?)",
        (
            actor["tenant_id"],
            entity,
            secrets.token_hex(16),
            record_id,
            now,
            encode(data),
            actor["id"],
        ),
    )


def set_manager(db, actor, employee_id, manager_id):
    if employee_id == manager_id:
        raise HTTPException(422, "A person cannot report to themselves.")
    for identifier in (employee_id, manager_id):
        if (
            identifier
            and not db.execute(
                "SELECT id FROM employees WHERE tenant_id=? AND id=?",
                (actor["tenant_id"], identifier),
            ).fetchone()
        ):
            raise HTTPException(404, "Reporting-tree member unavailable.")
    seen, current = {employee_id}, manager_id
    while current:
        if current in seen:
            raise HTTPException(422, "The reporting tree would contain a loop.")
        seen.add(current)
        row = db.execute(
            "SELECT manager_id FROM org_positions WHERE tenant_id=? AND employee_id=?",
            (actor["tenant_id"], current),
        ).fetchone()
        current = row["manager_id"] if row else None
    db.execute(
        "INSERT INTO org_positions(tenant_id,employee_id,manager_id) VALUES(?,?,?) ON CONFLICT(tenant_id,employee_id) DO UPDATE SET manager_id=excluded.manager_id",
        (actor["tenant_id"], employee_id, manager_id),
    )
