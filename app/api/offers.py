import hashlib
import json
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from app.api.employment import Confirm
from app.core.auth import current_user, write_access
from app.repositories.database import audit, connection
from app.security.policy import authorize_feature
from app.services import feature_actions
from app.services import offer_letters as offers

router = APIRouter(prefix="/api/offers", tags=["Offer letters"])


class Generate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    employee_version: int = Field(ge=1)
    terms: offers.Terms


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    action: Literal["sent", "hr_verified", "rejected", "withdrawn", "expired"]
    manual: bool = False
    legal_review_confirmed: bool = False


class Apply(Confirm):
    operation: Literal["offer.generate", "offer.change", "offer.upload"]


@router.get("/employees")
def employees(q: str = Query("", max_length=120), user=Depends(current_user)):
    authorize_feature(user, "offer.generate")
    with connection() as db:
        return [
            dict(r)
            for r in db.execute(
                "SELECT id,name,email,version,employment_status,status_reason FROM employees WHERE tenant_id=? AND deleted_at IS NULL AND (lower(name) LIKE ? OR lower(email) LIKE ?) ORDER BY name LIMIT 100",
                (user["tenant_id"], "%" + q.lower() + "%", "%" + q.lower() + "%"),
            )
        ]


@router.get("/defaults")
def defaults(user=Depends(current_user)):
    authorize_feature(user, "offer.generate")
    with connection() as db:
        row = db.execute(
            "SELECT configuration FROM company_config_md_versions WHERE tenant_id=? ORDER BY version DESC LIMIT 1",
            (user["tenant_id"],),
        ).fetchone()
    config = json.loads(row["configuration"]) if row else {}
    settings = config.get("offer_settings") or {}
    return {"validity_days": settings.get("validity_days", 14)}


@router.get("/signatories")
def signatories(user=Depends(current_user)):
    authorize_feature(user, "offer.generate")
    with connection() as db:
        return [
            dict(row)
            for row in db.execute(
                "SELECT id,name,email FROM users WHERE tenant_id=? AND role='hr_admin' AND disabled=0 ORDER BY name",
                (user["tenant_id"],),
            )
        ]


@router.get("/mine")
def mine(user=Depends(current_user)):
    if user["role"] != "employee":
        raise HTTPException(403, "Employee access required.")
    with connection() as db:
        person = db.execute(
            "SELECT id FROM employees WHERE user_id=? AND tenant_id=?",
            (user["id"], user["tenant_id"]),
        ).fetchone()
        if not person:
            raise HTTPException(404, "Employee unavailable.")
    return listing(person["id"], user)


@router.get("/employee/{employee_id}")
def listing(employee_id: str, user=Depends(current_user)):
    with connection() as db:
        offers.target(db, user, employee_id, "offer.read")
        return [
            offers.public(db, r)
            for r in db.execute(
                "SELECT * FROM offer_letters WHERE employee_id=? AND tenant_id=? ORDER BY letter_version DESC",
                (employee_id, user["tenant_id"]),
            )
            if user["role"] != "employee" or offers.published(r)
        ]


@router.post("/employee/{employee_id}/generate/preview")
def generate(employee_id: str, body: Generate, user=Depends(write_access)):
    with connection() as db:
        person = offers.target(db, user, employee_id, "offer.generate")
        if person["version"] != body.employee_version:
            raise HTTPException(409, "Employee changed. Refresh the profile.")
        offers.context(db, user, person, body.terms, "PREVIEW")
    return feature_actions.propose(
        user,
        "offer.generate",
        {
            "employee_id": employee_id,
            "employee_version": body.employee_version,
            "terms": body.terms.model_dump(mode="json"),
        },
    )


@router.post("/{identifier}/transition/preview")
def transition(identifier: str, body: Change, user=Depends(write_access)):
    action = "offer.send" if body.action == "sent" else "offer.verify"
    with connection() as db:
        row, _ = offers.get(db, user, identifier, action)
        if row["revision"] != body.revision:
            raise HTTPException(409, "Offer changed. Refresh it.")
    if body.action == "sent" and not body.legal_review_confirmed:
        raise HTTPException(422, "Confirm the company legal review before sending.")
    return feature_actions.propose(user, "offer.change", {"id": identifier, **body.model_dump()})


@router.post("/{identifier}/resend/preview")
def resend(identifier: str, user=Depends(write_access)):
    with connection() as db:
        row, person = offers.get(db, user, identifier, "offer.generate")
        body = Generate(
            employee_version=person["version"], terms=offers.Terms.model_validate_json(row["terms"])
        )
    return generate(person["id"], body, user)


@router.post("/{identifier}/signed/preview")
def upload(
    identifier: str,
    revision: int = Form(..., ge=1),
    file: UploadFile = File(...),
    user=Depends(write_access),
):
    with connection() as db:
        row, _ = offers.get(db, user, identifier, "offer.upload")
        if row["revision"] != revision or "signed_copy_received" not in offers.STATES.get(
            row["status"], set()
        ):
            raise HTTPException(409, "Offer is not accepting a signed copy.")
    content = file.file.read(10 * 1024 * 1024 + 1)
    mime, name = offers.validate_upload(content, file.filename or "signed-offer")
    identifier_staged = secrets.token_hex(16)
    with connection() as db:
        offers.validate_returned_copy(db, identifier, content)
        db.execute(
            "DELETE FROM offer_upload_staging WHERE expires<? OR (offer_id=? AND uploader=?)",
            (time.time(), identifier, user["id"]),
        )
        db.execute(
            "INSERT INTO offer_upload_staging(id,offer_id,tenant_id,uploader,content,mime,filename,expires) VALUES(?,?,?,?,?,?,?,?)",
            (
                identifier_staged,
                identifier,
                user["tenant_id"],
                user["id"],
                content,
                mime,
                name,
                time.time() + 900,
            ),
        )
        audit(db, None, user["id"], "signed_offer_prepared")
    return {
        **feature_actions.propose(
            user,
            "offer.upload",
            {"id": identifier, "revision": revision, "staged_id": identifier_staged},
        ),
        "file": {
            "filename": name,
            "mime": mime,
            "size": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
        },
    }


@router.post("/confirm")
def confirm(body: Apply, user=Depends(write_access)):
    handlers = {
        "offer.generate": offers.generate,
        "offer.change": offers.change,
        "offer.upload": offers.upload,
    }
    result = feature_actions.consume(
        user,
        body.confirmation_id,
        body.operation,
        lambda db, p: handlers[body.operation](db, user, p),
    )
    if body.operation == "offer.change" and result.get("delivery") == "sending":
        return offers.dispatch(result["id"], user)
    return result


@router.get("/files/{identifier}")
def download(identifier: str, user=Depends(current_user)):
    with connection() as db:
        row = db.execute("SELECT * FROM offer_files WHERE id=?", (identifier,)).fetchone()
        if not row:
            raise HTTPException(404, "Offer file unavailable.")
        offer, person = offers.get(db, user, row["offer_id"], "offer.read")
        audit(db, person["id"], user["id"], "offer_downloaded", row["category"])
        return Response(
            bytes(row["content"]),
            media_type=row["mime"],
            headers={
                "Content-Disposition": f'attachment; filename="{row["filename"]}"',
                "X-Content-SHA256": row["sha256"],
            },
        )
