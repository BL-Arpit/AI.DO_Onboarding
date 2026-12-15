"""V2 attachments stage evidence; confirmation alone mutates employee records."""

import base64
import json
import mimetypes
import secrets
import time
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile

from app.core.auth import current_user, write_access
from app.engine import actions, catalog, records
from app.engine.policy import authorize
from app.engine.storage import encode
from app.repositories.database import connection
from app.services.excel import parse_excel

router = APIRouter(tags=["Agent records"])


@router.post("/api/agent/attachments")
def attachment(
    request: Request,
    file: UploadFile = File(...),
    record_id: str | None = Form(default=None),
    document_type: str | None = Form(default=None),
    actor=Depends(write_access),
):
    content = file.file.read(request.app.state.settings.max_upload_bytes + 1)
    if not content or len(content) > request.app.state.settings.max_upload_bytes:
        raise HTTPException(413, "Upload a non-empty file within the configured size limit.")
    filename = Path((file.filename or "document").replace("\\", "/")).name[:150]
    suffix = Path(filename).suffix.lower()
    identifier = secrets.token_hex(16)
    with connection() as db:
        records.ensure(db)
        catalog.current(db, actor["tenant_id"])
        actions.install(db, actor["tenant_id"])
        if suffix in {".xls", ".xlsx"}:
            authorize(db, actor, "action:employee.bulk_create", "execute")
            try:
                parsed = parse_excel(
                    content, filename, schema_fields=catalog.fields(db, actor["tenant_id"])
                )
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            accepted = []
            rejected = list(parsed["rejected"])
            seen = set()
            for row in parsed["accepted"]:
                raw = row["person"]
                values = {
                    k: v
                    for k, v in raw.items()
                    if k in {f["key"] for f in catalog.fields(db, actor["tenant_id"])}
                }
                values.update(raw.get("metadata", {}))
                try:
                    values = records.validate_values(db, actor, values, required=True)
                    if (
                        values["email"] in seen
                        or db.execute(
                            "SELECT id FROM users WHERE email=?", (values["email"],)
                        ).fetchone()
                    ):
                        raise HTTPException(409, "Email already exists.")
                    seen.add(values["email"])
                    accepted.append({"row": row["row"], "values": values})
                except HTTPException as exc:
                    rejected.append(
                        {"row": row["row"], "name": raw.get("name", ""), "issues": [exc.detail]}
                    )
            if not accepted:
                raise HTTPException(
                    422,
                    {"message": "No valid new employee rows were found.", "row_errors": rejected},
                )
            result = {"accepted": accepted, "rejected": rejected, "sheet": parsed["sheet"]}
            kind = "workbook"
            target = None
            args = {"staged_id": identifier}
            action = "employee.bulk_create"
        else:
            person = records.employee(db, actor, record_id)
            authorize(db, actor, "action:document.attach", "execute", person)
            result = request.app.state.pipeline.process(content, filename, document_type)
            kind = "document"
            target = person["id"]
            args = {"staged_id": identifier, "version": person["version"]}
            action = "document.attach"
        db.execute(
            "INSERT INTO agent_upload_staging VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                identifier,
                actor["tenant_id"],
                actor["id"],
                target,
                kind,
                encode(result),
                base64.b64encode(content).decode(),
                filename,
                mimetypes.guess_type(filename)[0] or "application/octet-stream",
                time.time() + 600,
            ),
        )
    proposal = actions.propose(actor, [{"action": action, "arguments": args}])
    return {"type": "action_proposal", **proposal}


@router.get("/api/agent/records/{identifier}/onboarding")
def onboarding(identifier: str, actor=Depends(current_user)):
    with connection() as db:
        return records.onboarding(db, actor, None if identifier == "me" else identifier)


@router.get("/api/agent/requests")
def requests(actor=Depends(current_user)):
    with connection() as db:
        records.ensure(db)
        grants = authorize(db, actor, "requests", "read")
        sql = "SELECT * FROM employee_requests WHERE tenant_id=?"
        params = [actor["tenant_id"]]
        if all(r.get("scope") == "self" for r in grants):
            sql += " AND user_id=?"
            params.append(actor["id"])
        rows = []
        for row in db.execute(sql + " ORDER BY created DESC LIMIT 1000", tuple(params)).fetchall():
            person = db.execute(
                "SELECT * FROM employees WHERE id=? AND tenant_id=? AND deleted_at IS NULL",
                (row["employee_id"], actor["tenant_id"]),
            ).fetchone()
            if not person:
                continue
            try:
                authorize(db, actor, "requests", "read", dict(person))
            except HTTPException as exc:
                if exc.status_code in {403, 404}:
                    continue
                raise
            value = dict(row)
            for k in ("fields", "before_values"):
                value[k] = json.loads(value[k])
            rows.append(value)
        return {"requests": rows}


@router.get("/api/agent/documents/{identifier}/preview")
def preview(identifier: str, page: int = 1, actor=Depends(current_user)):
    from app.services.document_preview import render_document_page

    with connection() as db:
        row = db.execute(
            "SELECT d.employee_id,u.content FROM documents d JOIN document_uploads u ON u.doc_id=d.id JOIN employees e ON e.id=d.employee_id WHERE d.id=? AND e.tenant_id=? AND e.deleted_at IS NULL",
            (identifier, actor["tenant_id"]),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Document unavailable.")
        person = records.employee(db, actor, row["employee_id"])
        if not any(r.get("pii") for r in authorize(db, actor, "employees", "read", person)):
            raise HTTPException(403, "Document access is not permitted.")
        content = bytes(row["content"])
    image, count = render_document_page(content, page)
    return Response(
        image,
        media_type="image/png",
        headers={"X-Page-Count": str(count), "Cache-Control": "no-store"},
    )


@router.get("/api/agent/master.xlsx")
def master_workbook(actor=Depends(current_user)):
    from app.services.master_workbook import build

    with connection() as db:
        content = build(db, actor)
    return Response(
        content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="AI.DO-Master-Employees.xlsx"',
            "Cache-Control": "no-store",
        },
    )
