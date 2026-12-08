"""Phase 2: Golden characterization scenarios per role with replayable fake LLM transport."""

import io
import json
import os

import httpx
import pytest
from PIL import Image




def _fake_groq(monkeypatch, script):
    """Install a replayable MockTransport for Groq chat completions."""
    queue = list(script)
    Client = httpx.Client

    def handler(request):
        assert queue, f"Unexpected LLM call: {request.content[:200]}"
        item = queue.pop(0)
        if callable(item):
            item = item(json.loads(request.content))
        return httpx.Response(200, json=item)

    monkeypatch.setattr(
        groq_provider.httpx,
        "Client",
        lambda **kwargs: Client(**kwargs, transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-test-key")
    monkeypatch.setenv("CHAT_PROVIDER", "groq")
    monkeypatch.setenv("GGUF_MODEL_PATH", "")
    return queue


def _tool_resp(name, args):
    return {
        "choices": [
            {
                "finish_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args)},
                        }
                    ],
                },
            }
        ]
    }


def _text_resp(text):
    return {"choices": [{"finish_reason": "stop", "message": {"content": text}}]}


def test_golden_hr_add_and_invite_employee(world, monkeypatch):
    w = world
    _, owner, _ = w.company("gold1")
    hr = w.hr(owner, "gold1")
    _fake_groq(
        monkeypatch,
        [
            _tool_resp("employee_draft", {"name": "Rahul Verma", "email": "rahul@example.org", "phone": "9876543210", "new_task": True}),
            _text_resp("Review Rahul Verma's details before sending the invitation."),
        ],
    )
    draft_resp = w.chat(hr, "wnat to add emploee Rahul Verma, rahul@example.org, 9876543210")
    draft = draft_resp["messages"][-1]["data"]
    assert draft["type"] == "employee_draft"
    p = w.chat(hr, "Review", action="add", draft_id=draft["id"], fields={"name": "Rahul Verma", "email": "rahul@example.org", "phone": "9876543210"})
    assert p["messages"][-1]["data"]["type"] == "confirmation"
    w.confirm(hr, p)
    assert "rahul@example.org" in w.sent


def test_golden_super_admin_rename_company(world, monkeypatch):
    w = world
    sa, owner, _ = w.company("gold2")
    _fake_groq(
        monkeypatch,
        [_tool_resp("rename_company", {"organization_name": "Acme Traders", "new_task": True})],
    )
    pending = w.chat(sa, "renmae compny to Acme Traders")
    assert pending["messages"][-1]["data"]["type"] == "confirmation"
    w.confirm(sa, pending)
    assert owner.get("/api/organizations/current").json()["name"] == "Acme Traders"


def test_golden_permission_questions_and_role_denials(world):
    w = world
    sa, owner, _ = w.company("gold3")
    hr = w.hr(owner, "gold3")
    w.employee(hr, "emp3@example.org", "Emp Three")
    emp = w.login("emp3@example.org", activate=True)

    assert "owner" in w.chat(sa, "can i invite hr")["messages"][-1]["text"].lower()
    assert "super admin" in w.chat(owner, "can i rename the company")["messages"][-1]["text"].lower()
    assert "owner" in w.chat(hr, "can i appoint hr")["messages"][-1]["text"].lower()
    assert emp.get("/api/onboarding/employees").status_code == 403
    assert hr.post("/api/onboarding/admins", json={"name": "X", "email": "x@example.org"}).status_code == 403


def test_golden_document_upload_and_review(world, monkeypatch):
    w = world
    _, owner, _ = w.company("gold4")
    hr = w.hr(owner, "gold4")
    eid = w.employee(hr, "emp4@example.org", "Emp Four")
    emp = w.login("emp4@example.org", activate=True)

    from dataclasses import replace

    w.client.app.state.settings = replace(w.client.app.state.settings, document_mode="tesseract")
    monkeypatch.setattr(
        w.client.app.state.pipeline,
        "process",
        lambda data, fn, kind: {
            "classification": {"document_type": kind},
            "extraction": {"document_type": kind, "status": "partial", "extracted_data": {"name": "Emp Four"}},
        },
    )
    buf = io.BytesIO()
    Image.new("RGB", (30, 20)).save(buf, "PNG")
    for kind in ("PAN_CARD", "AADHAAR_CARD", "CHEQUE"):
        r = emp.post("/api/onboarding/me/documents", data={"document_type": kind}, files={"file": ("doc.png", buf.getvalue())})
        assert r.status_code == 200, r.text
    person = emp.get("/api/onboarding/me").json()
    sub = emp.post("/api/onboarding/me/submit", json={"version": person["version"]})
    assert sub.status_code == 200
    assert sub.json()["status"] == "submitted"
    onb = hr.post(f"/api/onboarding/employees/{eid}/onboard", json={"version": sub.json()["version"]})
    assert onb.status_code == 200
    assert onb.json()["status"] == "onboarded"


def test_golden_sheet_export(world, monkeypatch):
    w = world
    _, owner, _ = w.company("gold5")
    hr = w.hr(owner, "gold5")
    w.employee(hr, "emp5@example.org", "Emp Five")
    monkeypatch.setenv("FEATURE_SHEET_VIEWER", "true")
    from app.repositories.feature_schema import initialize as initialize_features
    from app.api.sheets import router as sheets_router

    initialize_features()
    w.client.app.include_router(sheets_router)
    created = hr.post("/api/sheets", json={"source": "employees", "title": "Staff"})
    assert created.status_code == 200
    sid = created.json()["id"]
    dl = hr.get(f"/api/sheets/{sid}/download?format=csv")
    assert dl.status_code == 200
    assert "Emp Five" in dl.text


@pytest.mark.skipif(os.getenv("RUN_LIVE_LLM_EVAL") != "1", reason="Live LLM eval is env-gated")
def test_live_llm_eval_smoke():
    assert os.getenv("GROQ_API_KEY")
