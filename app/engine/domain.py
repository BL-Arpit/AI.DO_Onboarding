"""Business operations behind the V2 registry and its one confirmation pipeline.

File processing stages uncommitted input; every business transition is an Action.
No chat routing or route-handler imports belong here.
"""

import json
import secrets
import time
from datetime import date
from email.message import EmailMessage

import httpx
from fastapi import HTTPException

from app.engine import catalog, jobs, workflows
from app.engine.actions import Action, register
from app.engine.modules import TEXT, VERSION, schema
from app.engine.policy import authorize
from app.engine.storage import audit
from app.repositories.database import connection
from app.services import employment
from app.services import offer_letters as offers


def employee(db, actor, identifier, action):
    row = db.execute(
        "SELECT * FROM employees WHERE id=? AND tenant_id=? AND deleted_at IS NULL",
        (identifier, actor["tenant_id"]),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Employee unavailable.")
    result = dict(row)
    authorize(db, actor, "action:" + action, "execute", result)
    return result


def offer(db, actor, identifier, action):
    row = db.execute(
        "SELECT * FROM offer_letters WHERE id=? AND tenant_id=?", (identifier, actor["tenant_id"])
    ).fetchone()
    if not row:
        raise HTTPException(404, "Offer unavailable.")
    person = employee(db, actor, row["employee_id"], action)
    return dict(row), person


def version(person, expected):
    if person["version"] != expected:
        raise HTTPException(409, "Employee changed. Request a new preview.")


def generate_preview(db, actor, payload):
    person = employee(db, actor, payload["employee_id"], "offer.generate")
    version(person, payload["employee_version"])
    terms = offers.Terms.model_validate(payload["terms"])
    offers.context(db, actor, person, terms, "PREVIEW")
    previous = db.execute(
        "SELECT delivery FROM offer_letters WHERE employee_id=? AND tenant_id=? ORDER BY letter_version DESC LIMIT 1",
        (person["id"], actor["tenant_id"]),
    ).fetchone()
    if previous and previous["delivery"] in {"sending", "delivery_unknown"}:
        raise HTTPException(409, "Resolve the previous offer delivery first.")
    return {
        "count": 1,
        "sample": [
            {"id": person["id"], "name": person["name"], "changes": "Generate a new offer draft"}
        ],
        "versions": [{"entity": "employees", "id": person["id"], "version": person["version"]}],
    }


def generate(db, actor, payload, idem):
    generate_preview(db, actor, payload)
    return offers.generate(db, actor, payload)


def transition_preview(db, actor, payload):
    action = payload["action"]
    grant = "offer.send" if action == "sent" else "offer.verify"
    row, person = offer(db, actor, payload["id"], grant)
    if row["revision"] != payload["revision"]:
        raise HTTPException(409, "Offer changed. Request a new preview.")
    if row["delivery"] in {"sending", "delivery_unknown"} and not (
        action == "sent" and payload.get("manual") and row["updated_at"] + 600 < time.time()
    ):
        raise HTTPException(
            409, "Check the sender mailbox and resolve the in-flight delivery first."
        )
    if action not in offers.STATES.get(row["status"], set()):
        raise HTTPException(409, "This offer cannot make that transition.")
    if action not in {"expired", "withdrawn"} and row["valid_until"] < date.today().isoformat():
        raise HTTPException(409, "This offer expired. Generate a new version.")
    if action == "expired" and row["valid_until"] >= date.today().isoformat():
        raise HTTPException(409, "The offer has not expired.")
    if action == "sent" and not payload.get("legal_review_confirmed"):
        raise HTTPException(422, "Confirm the company's legal review before sending.")
    if action in {"sent", "hr_verified"} and (
        person["deleted_at"] is not None
        or person.get("status_reason") in {"offboarded", "hr_deactivated"}
    ):
        raise HTTPException(409, "Restore/reactivate this employee before continuing.")
    if (
        action == "hr_verified"
        and not db.execute(
            "SELECT id FROM offer_files WHERE offer_id=? AND category='signed'", (row["id"],)
        ).fetchone()
    ):
        raise HTTPException(409, "Upload the signed copy before verifying it.")
    return {
        "count": 1,
        "sample": [
            {"id": row["id"], "name": person["name"], "before": row["status"], "after": action}
        ],
        "versions": [{"entity": "employees", "id": person["id"], "version": person["version"]}],
    }


def transition(db, actor, payload, idem):
    transition_preview(db, actor, payload)
    result = offers.change(db, actor, payload)
    if result.get("delivery") == "sending":
        identifier = jobs.enqueue(
            db,
            actor["tenant_id"],
            "offer.delivery",
            {"offer_id": payload["id"], "actor_id": actor["id"], "plan": idem.split(":")[0]},
            idem + ":offer-delivery",
        )
        result = {**result, "delivery_job": identifier, "delivery": "queued"}
    return result


def stage_signed(actor, identifier, revision, content, filename):
    """Validate/stage uploaded bytes; return arguments for an offer.signed proposal."""
    mime, safe_name = offers.validate_upload(content, filename)
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row, _ = offer(db, actor, identifier, "offer.upload")
        if (
            row["revision"] != revision
            or "signed_copy_received" not in offers.STATES.get(row["status"], set())
            or row["valid_until"] < date.today().isoformat()
        ):
            raise HTTPException(409, "This offer is not accepting a signed copy.")
        offers.validate_returned_copy(db, identifier, content)
        staged = secrets.token_hex(16)
        db.execute("DELETE FROM offer_upload_staging WHERE expires<?", (time.time(),))
        db.execute(
            "INSERT INTO offer_upload_staging(id,offer_id,tenant_id,uploader,content,mime,filename,expires) VALUES(?,?,?,?,?,?,?,?)",
            (
                staged,
                identifier,
                actor["tenant_id"],
                actor["id"],
                content,
                mime,
                safe_name,
                time.time() + 600,
            ),
        )
        audit(
            db,
            actor,
            "offer.signed_staged",
            identifier,
            {"filename": safe_name, "size": len(content)},
        )
    return {"id": identifier, "revision": revision, "staged_id": staged}


def signed_preview(db, actor, payload):
    row, person = offer(db, actor, payload["id"], "offer.upload")
    if (
        row["revision"] != payload["revision"]
        or "signed_copy_received" not in offers.STATES.get(row["status"], set())
        or row["valid_until"] < date.today().isoformat()
    ):
        raise HTTPException(409, "Offer changed or is not accepting signed copies.")
    staged = db.execute(
        "SELECT * FROM offer_upload_staging WHERE id=? AND offer_id=? AND tenant_id=? AND uploader=?",
        (payload["staged_id"], row["id"], actor["tenant_id"], actor["id"]),
    ).fetchone()
    if not staged or staged["expires"] <= time.time():
        raise HTTPException(409, "File staging expired. Upload the signed copy again.")
    offers.validate_returned_copy(db, row["id"], bytes(staged["content"]))
    return {
        "count": 1,
        "sample": [
            {
                "id": row["id"],
                "name": staged["filename"],
                "changes": "Record signed copy; activation requires a separate staff verification",
            }
        ],
        "versions": [{"entity": "employees", "id": person["id"], "version": person["version"]}],
    }


def signed(db, actor, payload, idem):
    signed_preview(db, actor, payload)
    return offers.upload(db, actor, payload)


def employment_preview(db, actor, payload):
    person = employee(db, actor, payload["id"], "employment.manage")
    version(person, payload["version"])
    if payload["state"] == "active" and (
        payload.get("reason") is not None or person["deleted_at"] is not None
    ):
        raise HTTPException(
            422, "Restore the account and clear the inactive reason before activation."
        )
    if payload["state"] == "inactive" and payload.get("reason") not in {
        "offboarded",
        "hr_deactivated",
    }:
        raise HTTPException(422, "Select an inactive reason.")
    if person.get("employment_status") == payload["state"] and person.get(
        "status_reason"
    ) == payload.get("reason"):
        raise HTTPException(409, "Employee is already in that state.")
    return {
        "count": 1,
        "sample": [{"id": person["id"], "name": person["name"], "after": payload["state"]}],
        "versions": [{"entity": "employees", "id": person["id"], "version": person["version"]}],
    }


def employment_change(db, actor, payload, idem):
    employment_preview(db, actor, payload)
    return employment.transition(
        db, actor, payload["id"], payload["state"], payload.get("reason"), payload["version"]
    )


def onboarding_evidence(db, actor, person):
    """Use the same checklist and name review evidence as the record workspace."""
    from app.engine import records

    docs = records.documents(db, person["id"])
    checklist = records.checklist(db, actor, person, docs)
    missing = [
        {
            "label": rule["label"],
            "required": rule["minimum"],
            "present": len(rule["uploaded_types"]),
        }
        for rule in checklist["requirements"]
        if rule["missing_count"]
    ]
    values = {**json.loads(person.get("metadata") or "{}"), **person}
    for field in catalog.fields(db, actor["tenant_id"]):
        if field.get("required") and values.get(field["key"]) in (None, ""):
            missing.append({"label": field["label"], "required": "value"})
    requirements = checklist["requirements"]
    government = next((rule for rule in requirements if rule["id"] == "government"), None)
    government_types = set(government["uploaded_types"]) if government else set()
    checks = [
        check
        for check in records.name_checks(db, person, docs)
        if check["type"] in government_types
    ]
    if any(rule["minimum"] for rule in requirements) and not checklist["fields_reviewed"]:
        missing.append(
            {"label": "Review the extracted document fields", "required": "confirmation"}
        )
    return {
        "missing": missing,
        "name_checks": checks,
        "requires_government_name": bool(government and government["minimum"]),
    }


def submit_preview(db, actor, payload):
    person = employee(db, actor, payload["id"], "onboarding.submit")
    version(person, payload["version"])
    if person["status"] != "draft":
        raise HTTPException(409, "Only a draft application can be submitted.")
    evidence = onboarding_evidence(db, actor, person)
    if evidence["missing"]:
        raise HTTPException(422, {"missing": evidence["missing"]})
    return {
        "count": 1,
        "sample": [{"id": person["id"], "name": person["name"], "after": "submitted"}],
        "versions": [{"entity": "employees", "id": person["id"], "version": person["version"]}],
    }


def submit(db, actor, payload, idem):
    submit_preview(db, actor, payload)
    return _onboarding_change(db, actor, payload["id"], "submitted", idem)


def review_preview(db, actor, payload):
    person = employee(db, actor, payload["id"], "onboarding.review")
    version(person, payload["version"])
    decision = payload["decision"]
    if decision != "offboard" and person["status"] != "submitted":
        raise HTTPException(409, "Choose a submitted application for review.")
    if decision == "onboard":
        evidence = onboarding_evidence(db, actor, person)
        checks = evidence["name_checks"]
        if (
            evidence["missing"]
            or any(c["result"] == "mismatch" for c in checks)
            or (
                evidence["requires_government_name"]
                and not any(c["result"] == "match" for c in checks)
            )
        ):
            raise HTTPException(
                422,
                {
                    "message": "Complete the checklist and resolve government-name evidence before approval.",
                    **evidence,
                },
            )
    return {
        "count": 1,
        "sample": [{"id": person["id"], "name": person["name"], "after": decision}],
        "versions": [{"entity": "employees", "id": person["id"], "version": person["version"]}],
    }


def review(db, actor, payload, idem):
    review_preview(db, actor, payload)
    decision = payload["decision"]
    state = {"onboard": "onboarded", "reopen": "draft", "offboard": "offboarded"}[decision]
    if decision == "offboard":
        person = employee(db, actor, payload["id"], "onboarding.review")
        db.execute(
            "UPDATE users SET disabled=1 WHERE id=? AND tenant_id=?",
            (person["user_id"], actor["tenant_id"]),
        )
        db.execute("DELETE FROM auth_sessions WHERE user_id=?", (person["user_id"],))
        db.execute(
            "UPDATE employees SET deleted_at=? WHERE id=? AND tenant_id=?",
            (time.time(), person["id"], actor["tenant_id"]),
        )
        employment.transition(db, actor, person["id"], "inactive", "offboarded", person["version"])
    return _onboarding_change(db, actor, payload["id"], state, idem)


def _onboarding_change(db, actor, identifier, state, idem):
    db.execute(
        "UPDATE employees SET status=?,version=version+1 WHERE id=? AND tenant_id=?",
        (state, identifier, actor["tenant_id"]),
    )
    workflows.history(db, actor, "employees", identifier, {"status": state})
    audit(db, actor, "onboarding." + state, identifier, {})
    jobs.emit(
        db,
        actor,
        "onboarding.changed",
        {"record_id": identifier, "state": state, "actor": actor["id"]},
        idem,
    )
    row = db.execute(
        "SELECT version FROM employees WHERE id=? AND tenant_id=?", (identifier, actor["tenant_id"])
    ).fetchone()
    return {"id": identifier, "status": state, "version": row["version"]}


def deliver_offer(tenant, payload, idem):
    """At-least-once outbox with an explicit no-resend path after uncertain delivery."""
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        account = db.execute(
            "SELECT * FROM users WHERE id=? AND tenant_id=? AND disabled=0",
            (payload["actor_id"], tenant),
        ).fetchone()
        if not account:
            raise HTTPException(403, "The offer sender is no longer active.")
        actor = dict(account)
        row, person = offer(db, actor, payload["offer_id"], "offer.send")
        if row["delivery"] != "sending":
            return {"id": row["id"], "delivery": row["delivery"]}
        job = db.execute(
            "SELECT attempts FROM jobs WHERE tenant_id=? AND idem=?", (tenant, idem)
        ).fetchone()
        if job and job["attempts"] > 1:
            db.execute(
                "UPDATE offer_letters SET delivery='delivery_unknown',status='draft',revision=revision+1,updated_at=? WHERE id=? AND tenant_id=?",
                (time.time(), row["id"], tenant),
            )
            return {"id": row["id"], "delivery": "delivery_unknown", "manual_review_required": True}
        pdf = db.execute(
            "SELECT content,filename FROM offer_files WHERE offer_id=? AND category='generated_pdf'",
            (row["id"],),
        ).fetchone()
        if not pdf:
            raise HTTPException(409, "Generated offer PDF unavailable.")
        message = EmailMessage()
        message["To"] = person["email"]
        message["Subject"] = "Your offer of employment"
        message.set_content(
            "Review the attached offer, sign it, and upload the returned copy in your onboarding account."
        )
        message.add_attachment(
            bytes(pdf["content"]), maintype="application", subtype="pdf", filename=pdf["filename"]
        )
    from app.engine.delivery import gmail

    try:
        gmail(message)
        outcome = "gmail_accepted"
    except httpx.RequestError:
        outcome = "delivery_unknown"
    except (httpx.HTTPStatusError, ValueError):
        outcome = "delivery_failed"
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute(
            "SELECT delivery FROM offer_letters WHERE id=? AND tenant_id=?",
            (payload["offer_id"], tenant),
        ).fetchone()
        if not current or current["delivery"] != "sending":
            raise HTTPException(409, "Delivery state changed; reconcile the sender mailbox.")
        db.execute(
            "UPDATE offer_letters SET delivery=?,status=?,revision=revision+1,updated_at=? WHERE id=? AND tenant_id=?",
            (
                outcome,
                "sent" if outcome == "gmail_accepted" else "draft",
                time.time(),
                payload["offer_id"],
                tenant,
            ),
        )
        audit(db, actor, "offer.delivery", payload["offer_id"], {"outcome": outcome, "job": idem})
    return {"id": payload["offer_id"], "delivery": outcome}


def install(db=None, tenant=None):
    register(
        Action(
            "offer.generate",
            schema(
                {
                    "employee_id": TEXT,
                    "employee_version": VERSION,
                    "terms": offers.Terms.model_json_schema(),
                },
                ["employee_id", "employee_version", "terms"],
            ),
            "action:offer.generate",
            "execute",
            generate_preview,
            generate,
        )
    )
    register(
        Action(
            "offer.transition",
            schema(
                {
                    "id": TEXT,
                    "revision": VERSION,
                    "action": {
                        "type": "string",
                        "enum": ["sent", "hr_verified", "rejected", "withdrawn", "expired"],
                    },
                    "manual": {"type": "boolean"},
                    "legal_review_confirmed": {"type": "boolean"},
                },
                ["id", "revision", "action"],
            ),
            "action:offer.transition",
            "execute",
            transition_preview,
            transition,
        )
    )
    register(
        Action(
            "offer.signed",
            schema(
                {"id": TEXT, "revision": VERSION, "staged_id": TEXT},
                ["id", "revision", "staged_id"],
            ),
            "action:offer.upload",
            "execute",
            signed_preview,
            signed,
        )
    )
    register(
        Action(
            "employment.change",
            schema(
                {
                    "id": TEXT,
                    "version": VERSION,
                    "state": {"type": "string", "enum": ["active", "inactive"]},
                    "reason": {
                        "type": ["string", "null"],
                        "enum": ["offboarded", "hr_deactivated", None],
                    },
                },
                ["id", "version", "state"],
            ),
            "action:employment.manage",
            "execute",
            employment_preview,
            employment_change,
        )
    )
    register(
        Action(
            "onboarding.submit",
            schema({"id": TEXT, "version": VERSION}, ["id", "version"]),
            "action:onboarding.submit",
            "execute",
            submit_preview,
            submit,
        )
    )
    register(
        Action(
            "onboarding.review",
            schema(
                {
                    "id": TEXT,
                    "version": VERSION,
                    "decision": {"type": "string", "enum": ["onboard", "reopen", "offboard"]},
                },
                ["id", "version", "decision"],
            ),
            "action:onboarding.review",
            "execute",
            review_preview,
            review,
        )
    )
    jobs.HANDLERS["offer.delivery"] = deliver_offer
