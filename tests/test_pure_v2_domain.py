"""Pure action registry domain journeys; no old chat/preview-confirm router calls."""

import io
import json
from datetime import date, timedelta

import pytest
from fastapi import HTTPException
from PIL import Image

from app.engine import actions, catalog, domain, storage
from app.engine.documents import company_markdown, rules_markdown
from app.repositories import database, feature_schema
from app.repositories.database import audit, connection
from app.services.tenant_metadata import DEFAULT_CONFIG


@pytest.fixture
def domain_world(tmp_path, monkeypatch):
    for name in ("DATABASE_URL", "POSTGRES_URL", "POSTGRESQL_URL", "MONGODB_URI", "QDRANT_URL"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("APP_ENV", "demo")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "domain.sqlite"))
    monkeypatch.setenv("APP_SECRET", "domain-test-secret-" + "x" * 40)
    monkeypatch.setenv("FEATURE_AGENT_V2", "true")
    monkeypatch.setenv("FEATURE_OFFER_LETTER", "true")
    monkeypatch.setenv("FEATURE_GOOGLE_LOGIN", "false")
    database.initialize()
    feature_schema.initialize()
    storage.initialize()
    from app.services.context_index import initialize

    initialize()
    actors = {}
    with connection() as db:
        db.execute(
            "INSERT INTO tenants(id,name,config,version,created) VALUES(?,?,?,1,0)",
            ("company", "Example Company", json.dumps(DEFAULT_CONFIG)),
        )
        for role, identifier, name in [
            ("super_admin", "sa", "Super Admin"),
            ("owner", "owner", "Company Owner"),
            ("hr_admin", "hr", "Nila Rao"),
            ("employee", "emp", "Rahul Kumar"),
        ]:
            db.execute(
                "INSERT INTO users(id,email,name,role,password,must_change,tenant_id) VALUES(?,?,?,?,?,0,?)",
                (
                    identifier,
                    identifier + "@example.org",
                    name,
                    role,
                    "synthetic-not-used-for-login",
                    "company",
                ),
            )
            actors[role] = {
                "id": identifier,
                "tenant_id": "company",
                "role": role,
                "must_change": 0,
                "name": name,
            }
        db.execute(
            "INSERT INTO employees(id,user_id,created_by,name,email,phone,client,track,status,tenant_id,metadata,employment_status,status_reason) VALUES('candidate','emp','hr','Rahul Kumar','emp@example.org','9876543210','','onboard','draft','company','{}','inactive','pending_verification')"
        )
        current = catalog.current(db, "company")
        company = current["company"]
        company["address"] = "123 Business Road, Bengaluru"
        rules = current["rules"]
        for role, action, scope in [
            ("employee", "onboarding.submit", "self"),
            ("hr_admin", "onboarding.review", "tenant"),
        ]:
            if not any(r["role"] == role and r["resource"] == "action:" + action for r in rules):
                rules.append(
                    {
                        "role": role,
                        "resource": "action:" + action,
                        "action": "execute",
                        "scope": scope,
                    }
                )
        compiled = {"company": company, "rules": rules, "notices": [], "questions": []}
        catalog.persist(
            db,
            "company",
            company_markdown(company),
            rules_markdown(rules, company["roles"]),
            compiled,
            "sa",
            current["version"],
        )
        # Compatibility with the retained renderer; the pure catalog adapter also has this address.
        db.execute(
            "INSERT INTO company_config_md_versions(tenant_id,version,markdown,configuration,actor,created) VALUES('company',1,'',?,'sa',0)",
            (json.dumps({"company": {"address": company["address"]}}),),
        )
        actions.install(db, "company")
    return actors


def terms():
    return {
        "designation": "Engineer",
        "department": "Engineering",
        "work_location": "Bengaluru",
        "reporting_manager": "Nila Rao",
        "joining_date": str(date.today() + timedelta(days=14)),
        "employment_type": "full_time",
        "probation": "3 months",
        "currency": "INR",
        "compensation": [{"label": "Annual gross", "annual_amount": "600000.00"}],
        "working_hours": "40 hours/week",
        "leave_policy": "20 days/year",
        "notice_period": "30 days",
        "valid_until": str(date.today() + timedelta(days=7)),
    }


def propose(actor, name, arguments):
    return actions.propose(actor, [{"action": name, "arguments": arguments}])


def apply(actor, name, arguments):
    plan = propose(actor, name, arguments)
    result = actions.confirm(actor, plan["token"])
    assert result["status"] == "completed", result
    return result["completed"][0]["result"]


def generate(actors):
    domain.install()
    return apply(
        actors["hr_admin"],
        "offer.generate",
        {"employee_id": "candidate", "employee_version": 1, "terms": terms()},
    )


def test_offer_is_only_created_on_generic_confirmation(domain_world):
    hr = domain_world["hr_admin"]
    plan = propose(
        hr, "offer.generate", {"employee_id": "candidate", "employee_version": 1, "terms": terms()}
    )
    with connection() as db:
        assert db.execute("SELECT count(*) AS n FROM offer_letters").fetchone()["n"] == 0
    result = actions.confirm(hr, plan["token"])
    assert result["status"] == "completed", result
    offer = result["completed"][0]["result"]
    assert offer["status"] == "draft"
    assert {f["category"] for f in offer["files"]} == {"generated_pdf", "generated_docx"}
    assert actions.confirm(hr, plan["token"]) == result


def test_send_waits_for_completed_bundle_and_records_mail_acceptance(domain_world, monkeypatch):
    actors = domain_world
    offer = generate(actors)
    sent = []
    monkeypatch.setattr(
        "app.engine.delivery.gmail",
        lambda message: sent.append(message) or {"status": "gmail_accepted"},
    )
    plan = propose(
        actors["hr_admin"],
        "offer.transition",
        {
            "id": offer["id"],
            "revision": offer["revision"],
            "action": "sent",
            "legal_review_confirmed": True,
        },
    )
    assert not sent
    with connection() as db:
        assert db.execute("SELECT count(*) AS n FROM jobs").fetchone()["n"] == 0
    result = actions.confirm(actors["hr_admin"], plan["token"])
    assert result["status"] == "completed", result
    assert result["completed"][0]["result"]["delivery"] == "queued"
    assert not sent
    from app.engine import jobs

    assert jobs.run_one()["status"] == "completed"
    assert len(sent) == 1 and sent[0].get_content_type() == "multipart/mixed"
    with connection() as db:
        row = db.execute("SELECT * FROM offer_letters WHERE id=?", (offer["id"],)).fetchone()
        assert row["status"] == "sent" and row["delivery"] == "gmail_accepted"
    assert actions.confirm(actors["hr_admin"], plan["token"]) == result
    assert jobs.run_one() is None


def test_signed_copy_and_staff_verification_are_separate_confirmed_actions(domain_world):
    actors = domain_world
    offer = generate(actors)
    offer = apply(
        actors["hr_admin"],
        "offer.transition",
        {
            "id": offer["id"],
            "revision": offer["revision"],
            "action": "sent",
            "manual": True,
            "legal_review_confirmed": True,
        },
    )
    image = Image.new("RGB", (50, 50), "white")
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    staged = domain.stage_signed(
        actors["employee"], offer["id"], offer["revision"], stream.getvalue(), "returned.png"
    )
    plan = propose(actors["employee"], "offer.signed", staged)
    with connection() as db:
        assert (
            db.execute("SELECT status FROM offer_letters WHERE id=?", (offer["id"],)).fetchone()[
                "status"
            ]
            == "sent"
        )
        assert (
            db.execute("SELECT count(*) AS n FROM offer_files WHERE category='signed'").fetchone()[
                "n"
            ]
            == 0
        )
    result = actions.confirm(actors["employee"], plan["token"])
    assert result["status"] == "completed", result
    signed = result["completed"][0]["result"]
    assert signed["status"] == "signed_copy_received"
    with connection() as db:
        assert (
            db.execute("SELECT employment_status FROM employees WHERE id='candidate'").fetchone()[
                "employment_status"
            ]
            == "inactive"
        )
    verified = apply(
        actors["hr_admin"],
        "offer.transition",
        {"id": signed["id"], "revision": signed["revision"], "action": "hr_verified"},
    )
    assert verified["status"] == "hr_verified"
    with connection() as db:
        assert (
            db.execute("SELECT employment_status FROM employees WHERE id='candidate'").fetchone()[
                "employment_status"
            ]
            == "active"
        )


def test_offer_preview_rejects_stale_revision_and_employee_staff_transition(domain_world):
    actors = domain_world
    offer = generate(actors)
    with pytest.raises(HTTPException) as error:
        propose(
            actors["hr_admin"],
            "offer.transition",
            {
                "id": offer["id"],
                "revision": 99,
                "action": "sent",
                "manual": True,
                "legal_review_confirmed": True,
            },
        )
    assert error.value.status_code == 409
    with pytest.raises(HTTPException) as error:
        propose(
            actors["employee"],
            "offer.transition",
            {"id": offer["id"], "revision": offer["revision"], "action": "withdrawn"},
        )
    assert error.value.status_code == 403


def add_documents(name="Rahul Kumar", reviewed=True):
    fields = {}
    with connection() as db:
        for kind in ("PAN_CARD", "AADHAAR_CARD", "CHEQUE"):
            extraction = {
                "supported": True,
                "status": "success",
                "is_mock": False,
                "extracted_data": {"name": name},
            }
            fields[kind] = extraction["extracted_data"]
            db.execute(
                "INSERT INTO documents(id,employee_id,kind,classification,extraction) VALUES(?,?,?,?,?)",
                (kind, "candidate", kind, "{}", json.dumps(extraction)),
            )
            audit(db, "candidate", "emp", "document_extracted", kind)
        db.execute("UPDATE employees SET fields=? WHERE id='candidate'", (json.dumps(fields),))
        if reviewed:
            audit(db, "candidate", "emp", "fields_confirmed", "All extracted fields reviewed")


def test_submit_and_review_read_the_published_catalog_checklist(domain_world):
    actors = domain_world
    with pytest.raises(HTTPException) as error:
        propose(actors["employee"], "onboarding.submit", {"id": "candidate", "version": 1})
    assert error.value.status_code == 422
    add_documents()
    submitted = apply(actors["employee"], "onboarding.submit", {"id": "candidate", "version": 1})
    assert submitted["status"] == "submitted"
    approved = apply(
        actors["hr_admin"],
        "onboarding.review",
        {"id": "candidate", "version": submitted["version"], "decision": "onboard"},
    )
    assert approved["status"] == "onboarded"


def test_review_blocks_mismatched_government_names(domain_world):
    actors = domain_world
    add_documents("A Different Person")
    submitted = apply(actors["employee"], "onboarding.submit", {"id": "candidate", "version": 1})
    with pytest.raises(HTTPException) as error:
        propose(
            actors["hr_admin"],
            "onboarding.review",
            {"id": "candidate", "version": submitted["version"], "decision": "onboard"},
        )
    assert error.value.status_code == 422
    with connection() as db:
        assert (
            db.execute("SELECT status FROM employees WHERE id='candidate'").fetchone()["status"]
            == "submitted"
        )
