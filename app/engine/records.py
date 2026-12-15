"""Document, workbook and employee-request actions for the single V2 pipeline."""

import base64
import json
import secrets
import time

from fastapi import HTTPException

from app.engine import catalog
from app.engine.actions import Action, register
from app.engine.modules import TEXT, VERSION, create_employee, schema, validate_values
from app.engine.policy import authorize, visible_fields
from app.engine.storage import audit, encode
from app.schemas.employee import EmployeeInput
from app.services.name_matching import name_check

STAGING = "id TEXT PRIMARY KEY,tenant_id TEXT NOT NULL,actor TEXT NOT NULL,record_id TEXT,kind TEXT NOT NULL,result TEXT NOT NULL,content TEXT NOT NULL,filename TEXT NOT NULL,mime TEXT NOT NULL,expires DOUBLE PRECISION NOT NULL"
REQUESTS = "id TEXT PRIMARY KEY,tenant_id TEXT NOT NULL,employee_id TEXT NOT NULL,user_id TEXT NOT NULL,message TEXT NOT NULL,fields TEXT NOT NULL,before_values TEXT NOT NULL,status TEXT NOT NULL,version INTEGER NOT NULL DEFAULT 1,created DOUBLE PRECISION NOT NULL,reviewed_by TEXT,note TEXT,reviewed DOUBLE PRECISION"


def ensure(db):
    db.execute(f"CREATE TABLE IF NOT EXISTS agent_upload_staging({STAGING})")
    db.execute(f"CREATE TABLE IF NOT EXISTS employee_requests({REQUESTS})")


def employee(db, actor, identifier=None):
    if identifier:
        row = db.execute(
            "SELECT * FROM employees WHERE id=? AND tenant_id=? AND deleted_at IS NULL",
            (identifier, actor["tenant_id"]),
        ).fetchone()
    else:
        row = db.execute(
            "SELECT * FROM employees WHERE user_id=? AND tenant_id=? AND deleted_at IS NULL",
            (actor["id"], actor["tenant_id"]),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Select an available employee record first.")
    value = dict(row)
    authorize(db, actor, "employees", "read", value)
    return value


def documents(db, record_id):
    result = []
    for row in db.execute(
        f"SELECT * FROM documents WHERE employee_id=? ORDER BY {db.row_order}", (record_id,)
    ):
        value = dict(row)
        value["classification"] = json.loads(value["classification"])
        value["extraction"] = json.loads(value["extraction"])
        result.append(value)
    return result


def name_checks(db, row, docs=None):
    fields = json.loads(row["fields"])
    latest = {d["kind"]: d for d in (docs if docs is not None else documents(db, row["id"]))}
    reviews = []
    for event in db.execute(
        "SELECT details FROM audit WHERE employee_id=? AND action='name_reviewed' ORDER BY id DESC",
        (row["id"],),
    ):
        try:
            reviews.append(json.loads(event["details"]))
        except (TypeError, ValueError):
            pass
    result = []
    for kind, doc in latest.items():
        values = fields.get(kind, {})
        name = values.get("name") or values.get("account_holder_name")
        check = name_check(row["name"], name)
        if check["reason"] == "middle_name_difference":
            review = next(
                (
                    r
                    for r in reviews
                    if r.get("document_id") == doc["id"]
                    and r.get("expected_name") == row["name"]
                    and r.get("extracted_name") == name
                ),
                None,
            )
            if review:
                check["review"] = review
                if review.get("decision") == "accepted":
                    check.update(
                        result="match", reason="middle_name_reviewed", review_required=False
                    )
        result.append(
            {
                "type": kind,
                "document_id": doc["id"],
                "expected_name": row["name"],
                "name": name,
                **check,
            }
        )
    return result


def checklist(db, actor, row, docs=None):
    docs = docs if docs is not None else documents(db, row["id"])
    current = catalog.current(db, actor["tenant_id"])["company"]
    latest = {d["kind"]: d for d in docs}
    usable = {
        kind
        for kind, doc in latest.items()
        if not doc["extraction"].get("is_mock")
        and doc["extraction"].get("status") in {"success", "partial"}
    }
    requirements = [
        {
            **rule,
            "uploaded_types": sorted(usable & set(rule["types"])),
            "missing_count": max(0, rule["minimum"] - len(usable & set(rule["types"]))),
        }
        for rule in current["documents"]
    ]
    reviewed = (
        db.execute(
            "SELECT max(id) AS n FROM audit WHERE employee_id=? AND action='fields_confirmed'",
            (row["id"],),
        ).fetchone()["n"]
        or -1
    )
    extracted = (
        db.execute(
            "SELECT max(id) AS n FROM audit WHERE employee_id=? AND action='document_extracted'",
            (row["id"],),
        ).fetchone()["n"]
        or -1
    )
    return {
        "requirements": requirements,
        "ready_to_submit": not any(r["missing_count"] for r in requirements),
        "fields_reviewed": reviewed > extracted,
        "document_count": len(docs),
        "identity_verified": False,
    }


def onboarding(db, actor, identifier=None):
    row = employee(db, actor, identifier)
    docs = documents(db, row["id"])
    allowed = visible_fields(
        db, actor, "employees", catalog.fields(db, actor["tenant_id"]), target=row
    )
    source = {**json.loads(row["metadata"]), **row}
    result = {
        "id": row["id"],
        "version": row["version"],
        "status": row["status"],
        "values": {f["key"]: source.get(f["key"]) for f in allowed},
        "checklist": checklist(db, actor, row, docs),
    }
    grants = authorize(db, actor, "employees", "read", row)
    if any(r.get("pii") for r in grants):
        result.update(
            fields=json.loads(row["fields"]),
            verification=json.loads(row["verification"]),
            documents=docs,
            name_checks=name_checks(db, row, docs),
        )
        audit(db, actor, "pii.read", row["id"], {"source": "onboarding_view"})
    else:
        result["documents"] = [{"id": d["id"], "kind": d["kind"]} for d in docs]
    return result


def staged(db, actor, identifier, kind):
    row = db.execute(
        "SELECT * FROM agent_upload_staging WHERE id=? AND tenant_id=? AND actor=? AND kind=?",
        (identifier, actor["tenant_id"], actor["id"], kind),
    ).fetchone()
    if not row or row["expires"] <= time.time():
        raise HTTPException(409, "Upload preview expired or unavailable. Upload the file again.")
    return dict(row)


def document_preview(db, actor, payload):
    stage = staged(db, actor, payload["staged_id"], "document")
    row = employee(db, actor, stage["record_id"])
    authorize(db, actor, "action:document.attach", "execute", row)
    if row["version"] != payload["version"] or row["status"] != "draft":
        raise HTTPException(409, "Employee changed or is not open for document uploads.")
    result = json.loads(stage["result"])
    extraction = result["extraction"]
    accepted = {
        kind
        for group in catalog.current(db, actor["tenant_id"])["company"]["documents"]
        for kind in group["types"]
    }
    if extraction.get("is_mock") or extraction["document_type"] not in accepted:
        raise HTTPException(
            422, "Upload a real document accepted by the current company checklist."
        )
    for doc in documents(db, row["id"]):
        if doc["kind"] != extraction["document_type"] and doc["classification"].get(
            "sha256"
        ) == result.get("sha256"):
            raise HTTPException(409, "This file was already attached as a different document type.")
    return {
        "count": 1,
        "sample": [
            {"id": row["id"], "name": row["name"], "document_type": extraction["document_type"]}
        ],
        "extracted_fields": extraction.get("extracted_data", {}),
        "versions": [{"entity": "employees", "id": row["id"], "version": row["version"]}],
    }


def attach(db, actor, payload, idem):
    document_preview(db, actor, payload)
    stage = staged(db, actor, payload["staged_id"], "document")
    row = employee(db, actor, stage["record_id"])
    result = json.loads(stage["result"])
    extraction = result["extraction"]
    kind = extraction["document_type"]
    classification = {**result["classification"], "sha256": result.get("sha256")}
    identifier = secrets.token_hex(12)
    db.execute(
        "INSERT INTO documents(id,employee_id,kind,classification,extraction) VALUES(?,?,?,?,?)",
        (identifier, row["id"], kind, encode(classification), encode(extraction)),
    )
    db.execute(
        "INSERT INTO document_uploads(doc_id,content) VALUES(?,?)",
        (identifier, base64.b64decode(stage["content"])),
    )
    fields = json.loads(row["fields"])
    fields[kind] = extraction["extracted_data"]
    db.execute(
        "UPDATE employees SET fields=?,verification='{}',version=version+1 WHERE id=? AND tenant_id=?",
        (encode(fields), row["id"], actor["tenant_id"]),
    )
    db.execute("DELETE FROM agent_upload_staging WHERE id=?", (stage["id"],))
    from app.repositories.database import audit as business_audit

    business_audit(db, row["id"], actor["id"], "document_extracted", kind)
    return {
        "id": row["id"],
        "document_id": identifier,
        "version": row["version"] + 1,
        "document_type": kind,
    }


def correct_preview(db, actor, payload):
    row = employee(db, actor, payload["id"])
    authorize(db, actor, "action:document.correct", "execute", row)
    if row["version"] != payload["version"] or row["status"] not in {"draft", "submitted"}:
        raise HTTPException(409, "Employee changed or is not open for field correction.")
    fields = json.loads(row["fields"])
    for kind, values in payload["fields"].items():
        if kind not in fields or not isinstance(values, dict) or set(values) - set(fields[kind]):
            raise HTTPException(422, "Only fields from uploaded document types may be corrected.")
        if any(
            k == "additional_fields"
            or (v is not None and (not isinstance(v, str) or len(v) > 2000))
            for k, v in values.items()
        ):
            raise HTTPException(422, "Use text or an empty value for document corrections.")
    return {
        "count": 1,
        "sample": [{"id": row["id"], "name": row["name"]}],
        "versions": [{"entity": "employees", "id": row["id"], "version": row["version"]}],
    }


def correct(db, actor, payload, idem):
    correct_preview(db, actor, payload)
    row = employee(db, actor, payload["id"])
    fields = json.loads(row["fields"])
    for kind, values in payload["fields"].items():
        fields[kind].update(values)
    db.execute(
        "UPDATE employees SET fields=?,verification='{}',version=version+1 WHERE id=? AND tenant_id=?",
        (encode(fields), row["id"], actor["tenant_id"]),
    )
    from app.repositories.database import audit as business_audit

    business_audit(
        db, row["id"], actor["id"], "fields_confirmed", encode({"types": list(payload["fields"])})
    )
    return {
        "id": row["id"],
        "version": row["version"] + 1,
        "corrected_types": list(payload["fields"]),
    }


def audit_preview(db, actor, payload):
    row = employee(db, actor, payload["id"])
    authorize(db, actor, "action:document.audit", "execute", row)
    if row["version"] != payload["version"]:
        raise HTTPException(409, "Employee changed. Review again.")
    return {
        "count": 1,
        "sample": [{"id": row["id"]}],
        "versions": [{"entity": "employees", "id": row["id"], "version": row["version"]}],
    }


def consistency_audit(db, actor, payload, idem):
    audit_preview(db, actor, payload)
    row = employee(db, actor, payload["id"])
    docs = documents(db, row["id"])
    checks = name_checks(db, row, docs)
    flow = checklist(db, actor, row, docs)
    issues = [
        f"{r['label']}: {r['missing_count']} document type(s) missing"
        for r in flow["requirements"]
        if r["missing_count"]
    ]
    issues += [f"{c['type']}: name requires review" for c in checks if c["result"] != "match"]
    if not flow["fields_reviewed"]:
        issues.append("Review and confirm the extracted document fields.")
    result = {
        "status": "needs_review" if issues else "checklist_complete",
        "issues": issues,
        "identity_verified": False,
    }
    db.execute(
        "UPDATE employees SET verification=?,version=version+1 WHERE id=? AND tenant_id=?",
        (encode(result), row["id"], actor["tenant_id"]),
    )
    return {"id": row["id"], "version": row["version"] + 1, **result}


def name_preview(db, actor, payload):
    row = employee(db, actor, payload["id"])
    authorize(db, actor, "action:document.name_review", "execute", row)
    if row["version"] != payload["version"] or row["status"] not in {"draft", "submitted"}:
        raise HTTPException(409, "Employee changed or is not open for review.")
    check = next((c for c in name_checks(db, row) if c["type"] == payload["document_type"]), None)
    if not check or check["reason"] not in {"middle_name_difference", "middle_name_reviewed"}:
        raise HTTPException(422, "Correct the actual name fields for this discrepancy.")
    return {
        "count": 1,
        "sample": [check],
        "versions": [{"entity": "employees", "id": row["id"], "version": row["version"]}],
    }


def name_review(db, actor, payload, idem):
    preview = name_preview(db, actor, payload)
    row = employee(db, actor, payload["id"])
    check = preview["sample"][0]
    from app.repositories.database import audit as business_audit

    business_audit(
        db,
        row["id"],
        actor["id"],
        "name_reviewed",
        encode(
            {
                "document_type": payload["document_type"],
                "document_id": check["document_id"],
                "expected_name": row["name"],
                "extracted_name": check["name"],
                "decision": payload["decision"],
                "reason": payload["reason"],
            }
        ),
    )
    db.execute(
        "UPDATE employees SET version=version+1 WHERE id=? AND tenant_id=?",
        (row["id"], actor["tenant_id"]),
    )
    return {"id": row["id"], "version": row["version"] + 1, "decision": payload["decision"]}


def bulk_preview(db, actor, payload):
    stage = staged(db, actor, payload["staged_id"], "workbook")
    data = json.loads(stage["result"])
    values = data["accepted"]
    seen = set()
    for record in values:
        clean = validate_values(db, actor, record["values"], required=True)
        if (
            clean["email"] in seen
            or db.execute("SELECT id FROM users WHERE email=?", (clean["email"],)).fetchone()
        ):
            raise HTTPException(409, "Workbook email now exists. Upload a fresh preview.")
        seen.add(clean["email"])
    return {
        "count": len(values),
        "sample": [r["values"] for r in values[:5]],
        "row_errors": data["rejected"],
        "versions": [],
    }


def bulk_create(db, actor, payload, idem):
    bulk_preview(db, actor, payload)
    stage = staged(db, actor, payload["staged_id"], "workbook")
    values = json.loads(stage["result"])["accepted"]
    created = [
        create_employee(db, actor, {"values": r["values"]}, f"{idem}:row:{r['row']}")
        for r in values
    ]
    db.execute("DELETE FROM agent_upload_staging WHERE id=?", (stage["id"],))
    return {"count": len(created), "created": created}


def contact_fields(values):
    if set(values) - {"name", "email", "phone"}:
        raise HTTPException(422, "Request only name, email or phone corrections.")
    try:
        return {k: getattr(EmployeeInput, k + "_clean")(v) for k, v in values.items()}
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(422, "Use valid contact values.") from None


def request_preview(db, actor, payload):
    row = employee(db, actor)
    if db.execute(
        "SELECT id FROM employee_requests WHERE employee_id=? AND status='pending'", (row["id"],)
    ).fetchone():
        raise HTTPException(409, "Cancel your pending request before creating another.")
    fields = contact_fields(payload.get("fields", {}))
    return {
        "count": 1,
        "sample": [{"id": row["id"], "message": payload["message"], "changes": fields}],
        "versions": [{"entity": "employees", "id": row["id"], "version": row["version"]}],
    }


def request_create(db, actor, payload, idem):
    request_preview(db, actor, payload)
    row = employee(db, actor)
    fields = contact_fields(payload.get("fields", {}))
    rid = secrets.token_hex(16)
    db.execute(
        "INSERT INTO employee_requests(id,tenant_id,employee_id,user_id,message,fields,before_values,status,created) VALUES(?,?,?,?,?,?,?,'pending',?)",
        (
            rid,
            actor["tenant_id"],
            row["id"],
            actor["id"],
            payload["message"],
            encode(fields),
            encode({k: row[k] for k in fields}),
            time.time(),
        ),
    )
    return {"id": rid, "status": "pending", "version": 1}


def request_target(db, actor, payload, action):
    row = db.execute(
        "SELECT * FROM employee_requests WHERE id=? AND tenant_id=?",
        (payload["id"], actor["tenant_id"]),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Request unavailable.")
    row = dict(row)
    authorize(db, actor, "action:request." + action, "execute", row)
    if row["status"] != "pending" or row["version"] != payload["version"]:
        raise HTTPException(409, "Request changed or was already reviewed.")
    return row


def request_cancel_preview(db, actor, payload):
    row = request_target(db, actor, payload, "cancel")
    return {"count": 1, "sample": [{"id": row["id"], "status": "pending"}], "versions": []}


def request_cancel(db, actor, payload, idem):
    row = request_target(db, actor, payload, "cancel")
    db.execute(
        "UPDATE employee_requests SET status='cancelled',version=version+1 WHERE id=?", (row["id"],)
    )
    return {"id": row["id"], "status": "cancelled", "version": row["version"] + 1}


def request_decision_preview(db, actor, payload):
    row = request_target(db, actor, payload, "decision")
    person = employee(db, actor, row["employee_id"])
    fields = json.loads(row["fields"])
    before = json.loads(row["before_values"])
    if payload["decision"] == "approved" and any(person[k] != v for k, v in before.items()):
        raise HTTPException(409, "Employee details changed. Request a fresh correction.")
    return {
        "count": 1,
        "sample": [
            {
                "id": row["id"],
                "employee_id": person["id"],
                "changes": fields,
                "decision": payload["decision"],
            }
        ],
        "versions": [{"entity": "employees", "id": person["id"], "version": person["version"]}],
    }


def request_decision(db, actor, payload, idem):
    request_decision_preview(db, actor, payload)
    row = request_target(db, actor, payload, "decision")
    if payload["decision"] == "approved" and json.loads(row["fields"]):
        from app.engine.accounts import update

        update(
            db,
            actor,
            {"id": row["user_id"], "changes": json.loads(row["fields"])},
            idem + ":contact",
        )
    db.execute(
        "UPDATE employee_requests SET status=?,version=version+1,reviewed_by=?,note=?,reviewed=? WHERE id=?",
        (payload["decision"], actor["id"], payload["note"], time.time(), row["id"]),
    )
    return {"id": row["id"], "status": payload["decision"], "version": row["version"] + 1}


def install(db=None, tenant=None):
    if db is not None:
        ensure(db)
    definitions = [
        (
            "document.attach",
            schema({"staged_id": TEXT, "version": VERSION}, ["staged_id", "version"]),
            document_preview,
            attach,
        ),
        (
            "document.correct",
            schema(
                {
                    "id": TEXT,
                    "version": VERSION,
                    "fields": {"type": "object", "minProperties": 1, "maxProperties": 8},
                },
                ["id", "version", "fields"],
            ),
            correct_preview,
            correct,
        ),
        (
            "document.audit",
            schema({"id": TEXT, "version": VERSION}, ["id", "version"]),
            audit_preview,
            consistency_audit,
        ),
        (
            "document.name_review",
            schema(
                {
                    "id": TEXT,
                    "version": VERSION,
                    "document_type": TEXT,
                    "decision": {"enum": ["accepted", "rejected"]},
                    "reason": {"type": "string", "minLength": 5, "maxLength": 1000},
                },
                ["id", "version", "document_type", "decision", "reason"],
            ),
            name_preview,
            name_review,
        ),
        (
            "employee.bulk_create",
            schema({"staged_id": TEXT}, ["staged_id"]),
            bulk_preview,
            bulk_create,
        ),
        (
            "request.create",
            schema(
                {
                    "message": {"type": "string", "minLength": 3, "maxLength": 2000},
                    "fields": {"type": "object", "maxProperties": 3},
                },
                ["message"],
            ),
            request_preview,
            request_create,
        ),
        (
            "request.cancel",
            schema({"id": TEXT, "version": VERSION}, ["id", "version"]),
            request_cancel_preview,
            request_cancel,
        ),
        (
            "request.decision",
            schema(
                {
                    "id": TEXT,
                    "version": VERSION,
                    "decision": {"enum": ["approved", "rejected"]},
                    "note": {"type": "string", "minLength": 3, "maxLength": 1000},
                },
                ["id", "version", "decision", "note"],
            ),
            request_decision_preview,
            request_decision,
        ),
    ]
    for name, spec, preview, execute in definitions:
        register(Action(name, spec, "action:" + name, "execute", preview, execute))
