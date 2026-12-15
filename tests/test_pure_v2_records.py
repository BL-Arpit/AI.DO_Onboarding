"""Real SQL/action-pipeline coverage for pure V2 documents, imports and requests."""

import io
import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.core.auth import current_user, write_access
from app.engine import actions, catalog, records, storage
from app.repositories.database import connection, initialize
from app.repositories.feature_schema import initialize as feature_initialize
from app.services.tenant_metadata import DEFAULT_CONFIG


@pytest.fixture
def record_world(tmp_path, monkeypatch):
    for name in ("DATABASE_URL", "POSTGRES_URL", "POSTGRESQL_URL", "MONGODB_URI", "QDRANT_URL"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("APP_ENV", "demo")
    monkeypatch.setenv("APP_SECRET", "records-test-" + "x" * 40)
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "records.sqlite"))
    monkeypatch.setenv("FEATURE_AGENT_V2", "true")
    monkeypatch.setenv("FEATURE_GOOGLE_LOGIN", "false")
    storage.initialize()
    initialize()
    feature_initialize()
    from app.services.context_index import initialize as context_initialize

    context_initialize()
    hr = dict(id="records-hr", tenant_id="records-company", role="hr_admin", must_change=0)
    own = dict(id="records-user", tenant_id="records-company", role="employee", must_change=0)
    with connection() as db:
        if "account_version" not in storage.columns(db, "users"):
            db.execute("ALTER TABLE users ADD COLUMN account_version INTEGER NOT NULL DEFAULT 1")
        db.execute(
            "INSERT INTO tenants(id,name,config,version,created) VALUES(?,?,?,1,0)",
            (hr["tenant_id"], "Records company", json.dumps(DEFAULT_CONFIG)),
        )
        for identifier, name, email, role in [
            (hr["id"], "HR Person", "hr@records.example", "hr_admin"),
            (own["id"], "Rahul Kumar", "rahul@records.example", "employee"),
            ("other-user", "Other Person", "other@records.example", "employee"),
        ]:
            db.execute(
                "INSERT INTO users(id,name,email,role,password,tenant_id) VALUES(?,?,?,?,?,?)",
                (identifier, name, email, role, "unused-password-hash", hr["tenant_id"]),
            )
        for eid, uid, name, email in [
            ("record-one", own["id"], "Rahul Kumar", "rahul@records.example"),
            ("record-two", "other-user", "Other Person", "other@records.example"),
        ]:
            db.execute(
                "INSERT INTO employees(id,user_id,created_by,name,email,phone,client,track,status,tenant_id,metadata) VALUES(?,?,?,?,?,?,?,'onboard','draft',?,'{}')",
                (eid, uid, hr["id"], name, email, "9876543210", "", hr["tenant_id"]),
            )
        catalog.current(db, hr["tenant_id"])
        records.install(db, hr["tenant_id"])
        for role, scope, names in [
            (
                "employee",
                "self",
                [
                    "document.attach",
                    "document.correct",
                    "document.audit",
                    "request.create",
                    "request.cancel",
                ],
            ),
            (
                "hr_admin",
                "tenant",
                [
                    "document.attach",
                    "document.correct",
                    "document.audit",
                    "document.name_review",
                    "employee.bulk_create",
                    "request.decision",
                ],
            ),
        ]:
            for index, name in enumerate(names):
                spec = {
                    "role": role,
                    "resource": "action:" + name,
                    "action": "execute",
                    "scope": scope,
                    "pii": True,
                }
                db.execute(
                    "INSERT INTO policy_rules VALUES(?,?,?,?,?,?)",
                    (
                        hr["tenant_id"],
                        role + "-records-" + str(index),
                        role,
                        spec["resource"],
                        "execute",
                        json.dumps(spec),
                    ),
                )
        actions.install(db, hr["tenant_id"])
    return hr, own


def browser(actor):
    from app.api.agent_records import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[write_access] = lambda: actor
    app.dependency_overrides[current_user] = lambda: actor
    app.state.settings = SimpleNamespace(max_upload_bytes=1024 * 1024)
    app.state.pipeline = SimpleNamespace(
        process=lambda content, filename, kind: {
            "sha256": "fixture-hash",
            "classification": {"document_type": kind or "PAN_CARD"},
            "extraction": {
                "document_type": kind or "PAN_CARD",
                "status": "success",
                "is_mock": False,
                "extracted_data": {"name": "Rahul Kumar", "pan_number": "ABCDE1234F"},
            },
        }
    )
    return TestClient(app)


def test_document_stages_then_confirms_and_blocks_other_employee(record_world):
    hr, own = record_world
    b = browser(own)
    denied = b.post(
        "/api/agent/attachments",
        data={"record_id": "record-two", "document_type": "PAN_CARD"},
        files={"file": ("pan.png", b"synthetic-document", "image/png")},
    )
    assert denied.status_code == 404
    response = b.post(
        "/api/agent/attachments",
        data={"document_type": "PAN_CARD"},
        files={"file": ("pan.png", b"synthetic-document", "image/png")},
    )
    assert response.status_code == 200, response.text
    proposal = response.json()
    with connection() as db:
        assert db.execute("SELECT count(*) AS n FROM documents").fetchone()["n"] == 0
    result = actions.confirm(own, proposal["token"])
    assert result["status"] == "completed", result
    with connection() as db:
        raw = db.execute("SELECT content FROM document_uploads").fetchone()["content"]
        assert bytes(raw) == b"synthetic-document"
    view = b.get("/api/agent/records/me/onboarding").json()
    assert view["version"] == 2 and view["fields"]["PAN_CARD"]["name"] == "Rahul Kumar"
    assert view["name_checks"][0]["result"] == "match"
    assert b.get("/api/agent/records/record-two/onboarding").status_code == 404
    assert actions.confirm(own, proposal["token"]) == result


def test_stale_upload_never_attaches(record_world):
    hr, own = record_world
    b = browser(own)
    proposal = b.post(
        "/api/agent/attachments",
        data={"document_type": "PAN_CARD"},
        files={"file": ("pan.png", b"doc", "image/png")},
    ).json()
    with connection() as db:
        db.execute("UPDATE employees SET version=version+1 WHERE id='record-one'")
    with pytest.raises(HTTPException) as caught:
        actions.confirm(own, proposal["token"])
    assert caught.value.status_code == 409
    with connection() as db:
        assert db.execute("SELECT count(*) AS n FROM documents").fetchone()["n"] == 0


def test_request_correction_changes_only_after_hr_confirmation(record_world):
    hr, own = record_world
    proposal = actions.propose(
        own,
        [
            {
                "action": "request.create",
                "arguments": {
                    "message": "Please correct my phone",
                    "fields": {"phone": "9998887776"},
                },
            }
        ],
    )
    request = actions.confirm(own, proposal["token"])["completed"][0]["result"]
    with connection() as db:
        assert (
            db.execute("SELECT phone FROM employees WHERE id='record-one'").fetchone()["phone"]
            == "9876543210"
        )
    review = actions.propose(
        hr,
        [
            {
                "action": "request.decision",
                "arguments": {
                    "id": request["id"],
                    "version": 1,
                    "decision": "approved",
                    "note": "Checked with employee",
                },
            }
        ],
    )
    result = actions.confirm(hr, review["token"])
    assert result["status"] == "completed", result
    with connection() as db:
        assert (
            db.execute("SELECT phone FROM employees WHERE id='record-one'").fetchone()["phone"]
            == "9998887776"
        )
        assert (
            db.execute(
                "SELECT status FROM employee_requests WHERE id=?", (request["id"],)
            ).fetchone()["status"]
            == "approved"
        )


def test_excel_row_errors_and_confirmed_import_are_idempotent(record_world):
    hr, own = record_world
    b = browser(hr)
    book = Workbook()
    sheet = book.active
    sheet.append(["name", "email", "phone"])
    sheet.append(["First New", "first@records.example", "9876543210"])
    sheet.append(["Duplicate Existing", "rahul@records.example", "9876543210"])
    sheet.append(["Bad Email", "bad-email", "9876543210"])
    sheet.append(["Second New", "second@records.example", "9876543210"])
    stream = io.BytesIO()
    book.save(stream)
    response = b.post(
        "/api/agent/attachments",
        files={
            "file": (
                "people.xlsx",
                stream.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert response.status_code == 200, response.text
    plan = response.json()
    assert plan["dry_run"][0]["count"] == 2
    assert len(plan["dry_run"][0]["row_errors"]) == 2
    with connection() as db:
        assert db.execute("SELECT count(*) AS n FROM employees").fetchone()["n"] == 2
    result = actions.confirm(hr, plan["token"])
    assert result["status"] == "completed", result
    assert actions.confirm(hr, plan["token"]) == result
    with connection() as db:
        assert db.execute("SELECT count(*) AS n FROM employees").fetchone()["n"] == 4
        assert (
            db.execute("SELECT count(*) AS n FROM jobs WHERE kind='invitation'").fetchone()["n"]
            == 2
        )
