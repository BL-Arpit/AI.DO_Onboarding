"""Versioned manual offer workflow. Signed uploads never activate employees automatically."""

import base64
import hashlib
import io
import json
import re
import secrets
import time
import zipfile
from datetime import date
from decimal import Decimal
from email.message import EmailMessage
from typing import Literal

import httpx
from defusedxml.ElementTree import fromstring
from fastapi import HTTPException
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field

from app.repositories.database import audit, connection
from app.security.policy import authorize_feature
from app.services import employment
from app.services.offer_templates import BuiltinOfferLetter

MIMES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "png": "image/png",
    "jpeg": "image/jpeg",
}
STATES = {
    "draft": {"sent", "withdrawn"},
    "sent": {"signed_copy_received", "expired", "withdrawn"},
    "signed_copy_received": {"hr_verified", "rejected", "withdrawn"},
    "rejected": {"signed_copy_received", "withdrawn", "expired"},
    "hr_verified": {"withdrawn"},
    "withdrawn": set(),
    "expired": set(),
}


class Component(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    label: str = Field(min_length=1, max_length=120)
    annual_amount: Decimal = Field(ge=0, max_digits=14, decimal_places=2)


class Terms(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    designation: str = Field(min_length=1, max_length=120)
    department: str = Field(min_length=1, max_length=120)
    work_location: str = Field(min_length=1, max_length=200)
    reporting_manager: str = Field(min_length=1, max_length=120)
    joining_date: date
    employment_type: Literal["full_time", "part_time", "fixed_term", "internship", "contractor"]
    probation: str = Field(min_length=1, max_length=300)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    compensation: list[Component] = Field(min_length=1, max_length=20)
    working_hours: str = Field(min_length=1, max_length=300)
    leave_policy: str = Field(min_length=1, max_length=300)
    notice_period: str = Field(min_length=1, max_length=300)
    valid_until: date
    hr_signatory_id: str | None = Field(default=None, max_length=40)


def target(db, actor, employee_id, action):
    authorize_feature(actor, action)
    row = db.execute(
        "SELECT * FROM employees WHERE id=? AND tenant_id=?", (employee_id, actor["tenant_id"])
    ).fetchone()
    if not row:
        raise HTTPException(404, "Offer unavailable.")
    authorize_feature(actor, action, dict(row))
    return row


def get(db, actor, identifier, action):
    row = db.execute(
        "SELECT * FROM offer_letters WHERE id=? AND tenant_id=?", (identifier, actor["tenant_id"])
    ).fetchone()
    if not row:
        raise HTTPException(404, "Offer unavailable.")
    person = target(db, actor, row["employee_id"], action)
    if actor["role"] == "employee" and action == "offer.read" and not published(row):
        raise HTTPException(404, "Offer unavailable.")
    return row, person


def published(row):
    return row["status"] != "draft" and row["delivery"] in {"sent_manually", "gmail_accepted"}


def validate_returned_copy(db, identifier, content):
    digest = hashlib.sha256(content).hexdigest()
    if db.execute(
        "SELECT 1 FROM offer_files WHERE offer_id=? AND category IN ('generated_pdf','generated_docx') AND sha256=?",
        (identifier, digest),
    ).fetchone():
        raise HTTPException(422, "This is the unchanged unsigned offer. Sign it and upload the returned copy. HR must still verify the signature.")


def public(db, row):
    return {
        k: row[k]
        for k in (
            "id",
            "employee_id",
            "letter_version",
            "revision",
            "status",
            "delivery",
            "reference",
            "created_at",
            "updated_at",
            "valid_until",
        )
    } | {
        "terms": json.loads(row["terms"]),
        "files": [
            dict(f)
            for f in db.execute(
                "SELECT id,category,mime,size,sha256,filename,created_at FROM offer_files WHERE offer_id=?",
                (row["id"],),
            )
        ],
    }


def context(db, actor, person, terms, reference):
    if (
        not person["user_id"]
        or person["deleted_at"] is not None
        or person["status_reason"] in ("offboarded", "hr_deactivated")
    ):
        raise HTTPException(
            409, "Restore/reactivate the employee account before preparing an offer."
        )
    company = db.execute("SELECT name FROM tenants WHERE id=?", (actor["tenant_id"],)).fetchone()
    version = db.execute(
        "SELECT configuration FROM company_config_md_versions WHERE tenant_id=? ORDER BY version DESC LIMIT 1",
        (actor["tenant_id"],),
    ).fetchone()
    address = (
        json.loads(version["configuration"]).get("company", {}).get("address", "")
        if version
        else ""
    )
    owner = db.execute(
        "SELECT name FROM users WHERE tenant_id=? AND role='owner' AND disabled=0",
        (actor["tenant_id"],),
    ).fetchone()
    hr_id = terms.hr_signatory_id or (actor["id"] if actor["role"] == "hr_admin" else None)
    hrs = db.execute(
        "SELECT id,name FROM users WHERE tenant_id=? AND role='hr_admin' AND disabled=0",
        (actor["tenant_id"],),
    ).fetchall()
    hr = (
        next((r for r in hrs if r["id"] == hr_id), None)
        if hr_id
        else (hrs[0] if len(hrs) == 1 else None)
    )
    missing = []
    if not address.strip():
        missing.append("company.address")
    if not owner:
        missing.append("owner_signatory")
    if not hr:
        missing.append("hr_signatory_id")
    if terms.valid_until < date.today():
        missing.append("valid_until (must not be in the past)")
    if missing:
        raise HTTPException(422, {"missing_fields": missing})
    values = {
        "company.name": company["name"],
        "company.address": address,
        "employee.name": person["name"],
        "offer.reference": reference,
        "offer.date": date.today().isoformat(),
        "offer.valid_until": terms.valid_until.isoformat(),
        "signatory.hr": hr["name"],
        "signatory.owner": owner["name"],
        "currency": terms.currency,
        "compensation": [(c.label, format(c.annual_amount, ".2f")) for c in terms.compensation],
    }
    for key, value in terms.model_dump(mode="json").items():
        values["job." + key] = value
    return values


def file(db, offer_id, category, content, mime, filename, actor):
    identifier = secrets.token_hex(16)
    db.execute(
        "INSERT INTO offer_files(id,offer_id,category,content,mime,filename,size,sha256,uploader,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            identifier,
            offer_id,
            category,
            content,
            mime,
            filename,
            len(content),
            hashlib.sha256(content).hexdigest(),
            actor["id"],
            time.time(),
        ),
    )
    return identifier


def generate(db, actor, payload):
    terms = Terms.model_validate(payload["terms"])
    person = target(db, actor, payload["employee_id"], "offer.generate")
    if person["version"] != payload["employee_version"]:
        raise HTTPException(409, "Employee changed. Preview the offer again.")
    last = db.execute(
        "SELECT * FROM offer_letters WHERE tenant_id=? AND employee_id=? ORDER BY letter_version DESC LIMIT 1",
        (actor["tenant_id"], person["id"]),
    ).fetchone()
    if last and last["delivery"] in ("sending", "delivery_unknown"):
        raise HTTPException(409, "Resolve the in-flight delivery before creating a revision.")
    identifier = secrets.token_hex(16)
    reference = "OFFER-" + date.today().strftime("%Y%m%d") + "-" + identifier[:8].upper()
    rendered = BuiltinOfferLetter().render(context(db, actor, person, terms, reference))
    if last:
        db.execute(
            "UPDATE offer_letters SET status='withdrawn',revision=revision+1,updated_at=? WHERE id=?",
            (time.time(), last["id"]),
        )
        audit(db, person["id"], actor["id"], "offer_superseded")
    now = time.time()
    number = last["letter_version"] + 1 if last else 1
    db.execute(
        "INSERT INTO offer_letters(id,tenant_id,employee_id,letter_version,revision,status,delivery,reference,terms,created_at,updated_at,valid_until,created_by) VALUES(?,?,?,?,1,'draft','not_sent',?,?,?,?,?,?)",
        (
            identifier,
            actor["tenant_id"],
            person["id"],
            number,
            reference,
            terms.model_dump_json(),
            now,
            now,
            terms.valid_until.isoformat(),
            actor["id"],
        ),
    )
    for kind, content in rendered.items():
        file(
            db, identifier, "generated_" + kind, content, MIMES[kind], reference + "." + kind, actor
        )
    audit(db, person["id"], actor["id"], "offer_generated")
    row = db.execute("SELECT * FROM offer_letters WHERE id=?", (identifier,)).fetchone()
    return public(db, row)


def change(db, actor, payload):
    action = payload["action"]
    role_action = "offer.send" if action == "sent" else "offer.verify"
    row, person = get(db, actor, payload["id"], role_action)
    if row["revision"] != payload["revision"]:
        raise HTTPException(409, "Offer changed. Review again.")
    if row["delivery"] in ("sending", "delivery_unknown") and not (
        action == "sent" and payload.get("manual") and row["updated_at"] + 600 < time.time()
    ):
        raise HTTPException(
            409, "Delivery is in flight. Check the sender mailbox before resolving it."
        )
    if action not in STATES.get(row["status"], set()):
        raise HTTPException(409, "Invalid offer transition.")
    if action not in ("expired", "withdrawn") and row["valid_until"] < date.today().isoformat():
        raise HTTPException(409, "Offer expired; issue a new version.")
    if action == "expired" and row["valid_until"] >= date.today().isoformat():
        raise HTTPException(409, "This offer has not expired.")
    if action == "sent":
        if not payload.get("legal_review_confirmed"):
            raise HTTPException(422, "Confirm the company legal review before sending.")
        if person["deleted_at"] is not None or person["status_reason"] in (
            "offboarded",
            "hr_deactivated",
        ):
            raise HTTPException(409, "Employee is offboarded or deactivated.")
        if not payload.get("manual"):
            db.execute(
                "UPDATE offer_letters SET delivery='sending',revision=revision+1,updated_at=? WHERE id=?",
                (time.time(), row["id"]),
            )
            audit(db, person["id"], actor["id"], "offer_send_requested")
            return {"id": row["id"], "delivery": "sending"}
    if action == "hr_verified":
        if not db.execute(
            "SELECT id FROM offer_files WHERE offer_id=? AND category='signed'", (row["id"],)
        ).fetchone():
            raise HTTPException(409, "A signed copy is required.")
        if (
            person["status_reason"] in ("offboarded", "hr_deactivated")
            or person["deleted_at"] is not None
        ):
            raise HTTPException(409, "Reactivate the employee explicitly before verifying.")
        if person["employment_status"] != "active":
            employment.transition(db, actor, person["id"], "active", None, person["version"])
    db.execute(
        "UPDATE offer_letters SET status=?,delivery=?,revision=revision+1,updated_at=? WHERE id=?",
        (action, "sent_manually" if action == "sent" else row["delivery"], time.time(), row["id"]),
    )
    audit(db, person["id"], actor["id"], "offer_" + action)
    return public(db, db.execute("SELECT * FROM offer_letters WHERE id=?", (row["id"],)).fetchone())


def dispatch(identifier, actor):
    with connection() as db:
        row, person = get(db, actor, identifier, "offer.send")
        if row["delivery"] != "sending":
            raise HTTPException(409, "Delivery request is not pending.")
        pdf = db.execute(
            "SELECT content,filename FROM offer_files WHERE offer_id=? AND category='generated_pdf'",
            (identifier,),
        ).fetchone()
        email = person["email"]
    from app.api.onboarding import _gmail_config

    try:
        token, sender = _gmail_config()
    except HTTPException:
        outcome = "delivery_failed"
    else:
        message = EmailMessage()
        message["From"] = sender
        message["To"] = email
        message["Subject"] = "Your offer of employment"
        message.set_content(
            "Please review the attached offer and upload your signed copy in your onboarding account."
        )
        message.add_attachment(
            bytes(pdf["content"]), maintype="application", subtype="pdf", filename=pdf["filename"]
        )
        try:
            response = httpx.post(
                "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                headers={"Authorization": "Bearer " + token},
                json={"raw": base64.urlsafe_b64encode(message.as_bytes()).decode()},
                timeout=8,
            )
            outcome = "gmail_accepted" if response.is_success else "delivery_failed"
        except httpx.RequestError:
            outcome = "delivery_unknown"
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row, person = get(db, actor, identifier, "offer.send")
        if row["delivery"] != "sending":
            raise HTTPException(409, "Delivery state changed; reconcile manually.")
        status = "sent" if outcome == "gmail_accepted" else "draft"
        db.execute(
            "UPDATE offer_letters SET status=?,delivery=?,revision=revision+1,updated_at=? WHERE id=?",
            (status, outcome, time.time(), identifier),
        )
        audit(db, person["id"], actor["id"], "offer_delivery", outcome)
        return public(
            db, db.execute("SELECT * FROM offer_letters WHERE id=?", (identifier,)).fetchone()
        )


def validate_upload(content, filename):
    if not content or len(content) > 10 * 1024 * 1024:
        raise HTTPException(413, "Signed copy must be nonempty and at most 10 MB.")
    kind = None
    try:
        if content.startswith(b"%PDF-"):
            import pypdfium2 as pdfium

            document = pdfium.PdfDocument(content)
            try:
                if not 1 <= len(document) <= 20:
                    raise ValueError()
            finally:
                document.close()
            if any(x in content for x in (b"/JavaScript", b"/Launch", b"/EmbeddedFile")):
                raise ValueError()
            kind = "pdf"
        elif content.startswith(b"PK\x03\x04"):
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                infos = archive.infolist()
                names = {i.filename for i in infos}
                if (
                    len(infos) > 2000
                    or sum(i.file_size for i in infos) > 20 * 1024 * 1024
                    or not {"[Content_Types].xml", "word/document.xml"} <= names
                ):
                    raise ValueError()
                if any(
                    i.flag_bits & 1
                    or ".." in i.filename.split("/")
                    or i.filename.lower().endswith(".bin")
                    or "embeddings/" in i.filename.lower()
                    for i in infos
                ):
                    raise ValueError()
                for item in infos:
                    if item.filename.endswith((".xml", ".rels")):
                        root = fromstring(archive.read(item))
                        if item.filename.endswith(".rels") and any(
                            n.attrib.get("TargetMode", "").lower() == "external"
                            or ":" in n.attrib.get("Target", "")
                            for n in root.iter()
                        ):
                            raise ValueError()
                if (
                    fromstring(archive.read("word/document.xml")).tag
                    != "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}document"
                ):
                    raise ValueError()
            kind = "docx"
        else:
            with Image.open(io.BytesIO(content)) as image:
                if image.format not in ("PNG", "JPEG") or image.width * image.height > 20000000:
                    raise ValueError()
                kind = "png" if image.format == "PNG" else "jpeg"
                image.verify()
    except Exception:
        raise HTTPException(
            415, "Upload a valid PDF, DOCX, PNG or JPEG signed copy without active content."
        ) from None
    stem = (
        re.sub(
            r"[^a-zA-Z0-9_-]", "-", filename.replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0]
        )[:60]
        or "signed-offer"
    )
    return MIMES[kind], stem + "." + ("jpg" if kind == "jpeg" else kind)


def upload(db, actor, payload):
    row, person = get(db, actor, payload["id"], "offer.upload")
    if (
        row["revision"] != payload["revision"]
        or "signed_copy_received" not in STATES.get(row["status"], set())
        or row["valid_until"] < date.today().isoformat()
        or person["deleted_at"] is not None
    ):
        raise HTTPException(409, "Offer is not accepting signed copies.")
    staged = db.execute(
        "SELECT * FROM offer_upload_staging WHERE id=? AND offer_id=? AND tenant_id=? AND uploader=?",
        (payload["staged_id"], row["id"], actor["tenant_id"], actor["id"]),
    ).fetchone()
    if not staged or staged["expires"] <= time.time():
        raise HTTPException(409, "Upload preview expired. Upload the file again.")
    validate_returned_copy(db, row["id"], bytes(staged["content"]))
    file(
        db, row["id"], "signed", bytes(staged["content"]), staged["mime"], staged["filename"], actor
    )
    db.execute("DELETE FROM offer_upload_staging WHERE id=?", (staged["id"],))
    db.execute(
        "UPDATE offer_letters SET status='signed_copy_received',revision=revision+1,updated_at=? WHERE id=?",
        (time.time(), row["id"]),
    )
    audit(db, person["id"], actor["id"], "signed_offer_received")
    return public(db, db.execute("SELECT * FROM offer_letters WHERE id=?", (row["id"],)).fetchone())
