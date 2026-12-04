"""Offer HTTP role plays: real SQL/auth/documents, mocked Gmail only."""

import io
import json
import zipfile
from datetime import date, timedelta

import httpx
import pytest
from docx import Document
from fastapi import HTTPException

from app.repositories import feature_schema
from app.repositories.database import connection
from app.services.offer_letters import validate_upload
from tests.test_company_roleplays import isolate_external_services, world  # noqa: F401


@pytest.fixture
def offer_world(world, monkeypatch):  # noqa: F811 - pytest fixture injection
    w = world
    sa, owner, tenant = w.company("offers")
    hr = w.hr(owner, "offers")
    monkeypatch.setenv("FEATURE_OFFER_LETTER", "true")
    feature_schema.initialize()
    from app.api.offers import router

    w.client.app.include_router(router)
    eid = w.employee(hr, "candidate@example.org")
    employee = w.login("candidate@example.org", activate=True)
    with connection() as db:
        db.execute(
            "INSERT INTO company_config_md_versions(tenant_id,version,markdown,configuration,actor,created) VALUES(?,1,'',?,?,0)",
            (
                tenant,
                json.dumps({"company": {"address": "123 Business Road, Bengaluru"}}),
                sa.get("/api/auth/session").json()["user"]["id"],
            ),
        )
    return w, sa, owner, hr, employee, eid


def terms():
    return dict(
        designation="Engineer",
        department="Engineering",
        work_location="Bengaluru",
        reporting_manager="Nila Rao",
        joining_date=str(date.today() + timedelta(days=14)),
        employment_type="full_time",
        probation="3 months",
        currency="INR",
        compensation=[{"label": "Annual gross", "annual_amount": "600000.00"}],
        working_hours="40 hours/week",
        leave_policy="20 days/year",
        notice_period="30 days",
        valid_until=str(date.today() + timedelta(days=7)),
    )


def signed_docx(content):
    """A visibly annotated synthetic returned copy; HR verification remains separate."""
    document = Document(io.BytesIO(content))
    document.add_paragraph("Candidate signature: Karthik Reddy (synthetic test)")
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def confirm(browser, proposal):
    assert proposal.status_code == 200, proposal.text
    body = proposal.json()
    return browser.post(
        "/api/offers/confirm", json={k: body[k] for k in ("confirmation_id", "operation")}
    )


def draft(hr, eid):
    person = hr.get("/api/onboarding/employees/" + eid).json()
    r = confirm(
        hr,
        hr.post(
            "/api/offers/employee/" + eid + "/generate/preview",
            json={"employee_version": person["version"], "terms": terms()},
        ),
    )
    assert r.status_code == 200, r.text
    return r.json()


def change(hr, offer, action, **extra):
    return confirm(
        hr,
        hr.post(
            "/api/offers/" + offer["id"] + "/transition/preview",
            json={"revision": offer["revision"], "action": action, **extra},
        ),
    )


def test_full_offer_manual_delivery_signed_upload_and_human_activation(offer_world):
    w, sa, owner, hr, employee, eid = offer_world
    assert hr.get("/api/offers/defaults").json() == {"validity_days": 14}
    assert hr.get("/api/offers/signatories").json()[0]["name"]
    assert employee.get("/api/offers/defaults").status_code == 403
    offer = draft(hr, eid)
    assert offer["status"] == "draft" and len(offer["files"]) == 2
    pdf = next(f for f in offer["files"] if f["category"] == "generated_pdf")
    docx = next(f for f in offer["files"] if f["category"] == "generated_docx")
    assert employee.get("/api/offers/mine").json() == []
    assert employee.get("/api/offers/files/" + pdf["id"]).status_code == 404
    content = hr.get("/api/offers/files/" + pdf["id"]).content
    assert content.startswith(b"%PDF-")
    docx_content = hr.get("/api/offers/files/" + docx["id"]).content
    document = Document(io.BytesIO(docx_content))
    text = "\n".join(p.text for p in document.paragraphs)
    assert "Karthik Reddy" in text and "123 Business Road" in text and "Engineer" in text
    assert "600000.00" in document.tables[0].cell(1, 1).text
    assert employee.get("/api/auth/session").json()["user"]["restricted"] is True
    assert (
        employee.post(
            "/api/offers/" + offer["id"] + "/transition/preview",
            json={"revision": 1, "action": "sent", "legal_review_confirmed": True},
        ).status_code
        == 403
    )
    sent = change(hr, offer, "sent", manual=True, legal_review_confirmed=True)
    assert sent.status_code == 200, sent.text
    sent = sent.json()
    assert sent["status"] == "sent" and sent["delivery"] == "sent_manually"
    assert employee.get("/api/offers/mine").json()[0]["id"] == sent["id"]
    assert employee.get("/api/offers/files/" + pdf["id"]).status_code == 200
    unchanged = employee.post(
        "/api/offers/" + sent["id"] + "/signed/preview", data={"revision": sent["revision"]},
        files={"file": ("unsigned.pdf", content, "application/pdf")},
    )
    assert unchanged.status_code == 422
    uploaded = confirm(
        employee,
        employee.post(
            "/api/offers/" + sent["id"] + "/signed/preview",
            data={"revision": sent["revision"]},
            files={"file": ("signed.docx", signed_docx(docx_content))},
        ),
    )
    assert uploaded.status_code == 200, uploaded.text
    uploaded = uploaded.json()
    assert uploaded["status"] == "signed_copy_received"
    assert employee.get("/api/auth/session").json()["user"]["restricted"] is True
    assert (
        employee.post(
            "/api/offers/" + sent["id"] + "/transition/preview",
            json={"revision": uploaded["revision"], "action": "hr_verified"},
        ).status_code
        == 403
    )
    verified = change(hr, uploaded, "hr_verified")
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "hr_verified"
    assert employee.get("/api/auth/session").json()["user"]["employment_status"] == "active"
    with connection() as db:
        assert (
            db.execute("SELECT employment_status FROM employees WHERE id=?", (eid,)).fetchone()[
                "employment_status"
            ]
            == "active"
        )
        assert db.execute("SELECT id FROM audit WHERE action='offer_hr_verified'").fetchone()


def test_offer_missing_config_stale_confirm_replay_and_superseding(offer_world):
    w, sa, owner, hr, employee, eid = offer_world
    person = hr.get("/api/onboarding/employees/" + eid).json()
    body = {"employee_version": person["version"], "terms": terms()}
    preview = hr.post("/api/offers/employee/" + eid + "/generate/preview", json=body)
    assert (
        owner.post(
            "/api/offers/confirm",
            json={k: preview.json()[k] for k in ("confirmation_id", "operation")},
        ).status_code
        == 404
    )
    first = confirm(hr, preview)
    assert first.status_code == 200
    assert confirm(hr, preview).status_code == 409
    second = confirm(hr, hr.post("/api/offers/" + first.json()["id"] + "/resend/preview"))
    assert second.status_code == 200, second.text
    assert second.json()["letter_version"] == 2
    assert employee.get("/api/offers/mine").json() == []
    assert owner.get("/api/offers/employee/" + eid).json()[1]["status"] == "withdrawn"
    assert (
        hr.post(
            "/api/offers/" + first.json()["id"] + "/transition/preview",
            json={
                "revision": first.json()["revision"],
                "action": "sent",
                "manual": True,
                "legal_review_confirmed": True,
            },
        ).status_code
        == 409
    )
    assert (
        hr.post(
            "/api/offers/employee/" + eid + "/generate/preview",
            json={**body, "employee_version": 999},
        ).status_code
        == 409
    )
    with connection() as db:
        db.execute("DELETE FROM company_config_md_versions")
    missing = hr.post("/api/offers/employee/" + eid + "/generate/preview", json=body)
    assert missing.status_code == 422 and "company.address" in missing.text


def test_gmail_failure_never_claims_sent_and_success_is_mocked(offer_world, monkeypatch):
    from app.api import onboarding

    w, sa, owner, hr, employee, eid = offer_world
    offer = draft(hr, eid)

    def absent():
        raise HTTPException(503, "Credentials absent")

    monkeypatch.setattr(onboarding, "_gmail_config", absent)
    failed = change(hr, offer, "sent", legal_review_confirmed=True)
    assert failed.status_code == 200, failed.text
    assert failed.json()["status"] == "draft" and failed.json()["delivery"] == "delivery_failed"
    monkeypatch.setattr(onboarding, "_gmail_config", lambda: ("stub-token", "hr@example.org"))
    monkeypatch.setattr(
        httpx, "post", lambda *a, **k: httpx.Response(200, json={"id": "gmail-stub"})
    )
    sent = change(hr, failed.json(), "sent", legal_review_confirmed=True)
    assert sent.status_code == 200, sent.text
    assert sent.json()["status"] == "sent" and sent.json()["delivery"] == "gmail_accepted"


def test_offer_tenant_scope_invalid_upload_and_no_verification_without_signature(offer_world):
    w, sa, owner, hr, employee, eid = offer_world
    offer = draft(hr, eid)
    _, other_owner, _ = w.company("foreign-offer")
    assert other_owner.get("/api/offers/employee/" + eid).status_code == 404
    assert other_owner.get("/api/offers/files/" + offer["files"][0]["id"]).status_code == 404
    w.employee(hr, "another@example.org")
    other = w.login("another@example.org", activate=True)
    assert other.get("/api/offers/employee/" + eid).status_code == 404
    assert other.get("/api/offers/files/" + offer["files"][0]["id"]).status_code == 404
    assert change(hr, offer, "hr_verified").status_code == 409
    sent = change(hr, offer, "sent", manual=True, legal_review_confirmed=True).json()
    bad = employee.post(
        "/api/offers/" + sent["id"] + "/signed/preview",
        data={"revision": sent["revision"]},
        files={"file": ("bad.pdf", b"not-a-pdf", "application/pdf")},
    )
    assert bad.status_code == 415
    assert employee.get("/api/offers/mine").json()[0]["status"] == "sent"


@pytest.mark.parametrize("content", [b"", b"%PDF-corrupt", b"x" * (10 * 1024 * 1024 + 1)])
def test_signed_upload_rejects_invalid_content(content):
    with pytest.raises(HTTPException):
        validate_upload(content, "signed.pdf")


def test_docx_active_content_rejected():
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "<document/>")
        z.writestr("word/vbaProject.bin", b"macro")
    with pytest.raises(HTTPException) as e:
        validate_upload(stream.getvalue(), "signed.docx")
    assert e.value.status_code == 415


def test_unknown_gmail_delivery_blocks_retry_and_requires_manual_reconciliation(
    offer_world, monkeypatch
):
    from app.api import onboarding

    w, sa, owner, hr, employee, eid = offer_world
    offer = draft(hr, eid)
    monkeypatch.setattr(onboarding, "_gmail_config", lambda: ("stub", "hr@example.org"))

    def timeout(*a, **k):
        raise httpx.ReadTimeout("response lost")

    monkeypatch.setattr(httpx, "post", timeout)
    uncertain = change(hr, offer, "sent", legal_review_confirmed=True).json()
    assert uncertain["delivery"] == "delivery_unknown" and uncertain["status"] == "draft"
    retry = change(hr, uncertain, "sent", legal_review_confirmed=True)
    assert retry.status_code == 409
    assert confirm(hr, hr.post("/api/offers/" + offer["id"] + "/resend/preview")).status_code == 409
    with connection() as db:
        db.execute("UPDATE offer_letters SET updated_at=updated_at-601 WHERE id=?", (offer["id"],))
    reconciled = change(hr, uncertain, "sent", manual=True, legal_review_confirmed=True)
    assert reconciled.status_code == 200, reconciled.text
    assert reconciled.json()["delivery"] == "sent_manually"


def test_signed_upload_cancel_and_stale_preview_do_not_write(offer_world):
    from app.api.feature_actions import router as cancellation

    w, sa, owner, hr, employee, eid = offer_world
    w.client.app.include_router(cancellation)
    offer = change(hr, draft(hr, eid), "sent", manual=True, legal_review_confirmed=True).json()
    docx = next(f for f in offer["files"] if f["category"] == "generated_docx")
    content = signed_docx(employee.get("/api/offers/files/" + docx["id"]).content)
    proposal = employee.post(
        "/api/offers/" + offer["id"] + "/signed/preview",
        data={"revision": offer["revision"]},
        files={"file": ("signed.docx", content)},
    )
    assert proposal.status_code == 200, proposal.text
    assert (
        employee.delete("/api/feature-actions/" + proposal.json()["confirmation_id"]).status_code
        == 200
    )
    assert confirm(employee, proposal).status_code == 409
    assert employee.get("/api/offers/mine").json()[0]["status"] == "sent"
    assert not any(
        f["category"] == "signed" for f in employee.get("/api/offers/mine").json()[0]["files"]
    )
