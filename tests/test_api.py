"""FastAPI integration tests with a disposable database, simulated inference and synthetic accounts."""

import sqlite3, base64, json, httpx, pytest
from fastapi.testclient import TestClient
from main import app
from auth import ph, buckets
from database import select, rows, jobs


@pytest.fixture
def client(tmp_path, monkeypatch):
    buckets.clear()  # Each disposable database starts with fresh rate limits.
    path = tmp_path / "test.db"
    with sqlite3.connect(path) as c:
        c.executescript(open("tests/existing-sqlite.sql").read())
        for i, role in enumerate(["hr_admin", "employee", "owner"]):
            c.execute(
                "INSERT INTO users(id,name,email,password,role,tenant_id) VALUES(?,?,?,?,?,?)",
                (
                    str(i),
                    role,
                    role + "@example.org",
                    ph.hash("SyntheticPass123"),
                    role,
                    "t",
                ),
            )
    for k, v in dict(
        DATABASE_URL="sqlite:///" + str(path),
        DATABASE_LAYOUT="existing",
        OLLAMA_BASE_URL="https://example.org/v1",
        OLLAMA_MODEL="qwen2.5:7b",
        LLM_PROVIDER="ollama",
        SMTP_HOST="localhost",
        SMTP_FROM="test@example.org",
    ).items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr("main.deliver", lambda *args: None)
    with TestClient(app) as cl:
        login(cl, "hr_admin")
        yield cl


def login(cl, role):
    r = cl.post(
        "/api/auth/login",
        json={"email": role + "@example.org", "password": "SyntheticPass123"},
    )
    assert r.status_code == 200, r.text
    cl.headers["x-csrf-token"] = r.json()["csrf_token"]


def add(client, name="Sample"):
    return client.post(
        "/api/proposals",
        json={
            "operation": "employee.create",
            "input": {
                "values": dict(name=name, email="new@example.org", phone="9876543210")
            },
        },
    )


def test_review(client):
    r = add(client)
    assert r.status_code == 200, r.text
    db = app.state.db
    with db.engine.connect() as c:
        assert not rows(c, select(db.employees)) and not rows(c, select(jobs))
    url = "/api/actions/" + r.json()["proposal"] + "/confirm"
    assert client.post(url, json={}, headers={"x-csrf-token": "bad"}).status_code == 403
    result = client.post(url, json={})
    assert result.status_code == 200, result.text
    assert client.post(url, json={}).status_code == 409
    with db.engine.connect() as c:
        assert len(rows(c, select(db.employees))) == len(rows(c, select(jobs))) == 1


def test_roles(client):
    key = add(client).json()["proposal"]
    login(client, "employee")
    assert add(client).status_code == 403
    assert client.post("/api/actions/" + key + "/confirm", json={}).status_code == 409


def test_chat(client, monkeypatch):
    count = []

    def model(req):
        body = json.loads(req.content)
        assert body["stream"] is False and body["model"] == "qwen2.5:7b"
        count.append(1)
        reply = (
            {
                "tool_calls": [
                    {
                        "id": "a",
                        "type": "function",
                        "function": {"name": "get_current_user", "arguments": "{}"},
                    }
                ]
            }
            if len(count) == 1
            else {"content": "Signed in."}
        )
        return httpx.Response(
            200, json={"choices": [{"message": reply}], "usage": {"total_tokens": 20}}
        )

    monkeypatch.setattr(
        app.state, "transport", httpx.MockTransport(model), raising=False
    )
    key = client.get("/api/conversation-home").json()["id"]
    url = "/api/conversations/" + key
    r = client.post(url + "/turn", json={"text": "Who am I?"})
    assert r.status_code == 200, r.text
    assert r.json()["messages"][-1]["text"] == "Signed in." and len(count) == 2
    login(client, "employee")
    assert client.get(url).status_code == 404


def test_upload(client):
    import io
    from docx import Document

    doc = Document()
    doc.add_paragraph("Synthetic text")
    f = io.BytesIO()
    doc.save(f)
    payload = dict(filename="test.docx", base64=base64.b64encode(f.getvalue()).decode())
    r = client.post("/api/uploads", json=payload)
    assert r.status_code == 200, r.text
    path = "/api/files/" + r.json()["id"]
    assert client.get(path).status_code == 403
    login(client, "employee")
    assert client.get(path).status_code == 403


def test_cancel(client):
    key = add(client).json()["proposal"]
    url = "/api/actions/" + key + "/"
    assert client.post(url + "cancel", json={}).status_code == 200
    assert client.post(url + "confirm", json={}).status_code == 409


def test_login(client):
    assert client.get("/api/schema").status_code == 200
    assert client.post("/api/auth/logout", json={}).status_code == 200
    assert client.get("/api/auth/session").status_code == 401


def test_onboarding(client):
    def execute(name, payload):
        result = client.post(
            "/api/proposals", json={"operation": name, "input": payload}
        )
        assert result.status_code == 200, result.text
        confirmed = client.post(
            "/api/actions/" + result.json()["proposal"] + "/confirm", json={}
        )
        assert confirmed.status_code == 200, confirmed.text

    execute(
        "employee.create",
        {
            "values": {
                "name": "A Person",
                "email": "person@example.org",
                "phone": "1234567890",
            }
        },
    )
    db = app.state.db
    with db.engine.connect() as c:
        key = rows(c, select(db.employees))[0]["id"]
    blocked = client.post(
        "/api/proposals",
        json={"operation": "onboarding.submit", "input": dict(id=key, version=1)},
    )
    assert blocked.status_code == 409
    import io
    from docx import Document

    for v, kind in enumerate(("PAN_CARD", "AADHAAR_CARD", "CHEQUE"), 1):
        doc = Document()
        doc.add_paragraph("A Person " + kind)
        buf = io.BytesIO()
        doc.save(buf)
        blob = client.post(
            "/api/uploads",
            json={
                "filename": "doc.docx",
                "base64": base64.b64encode(buf.getvalue()).decode(),
            },
        ).json()
        execute(
            "document.attach",
            dict(
                id=key,
                version=v,
                kind=kind,
                blob_id=blob["id"],
                fields={"name": "A Person"},
            ),
        )
    execute("onboarding.submit", dict(id=key, version=4))
    with db.engine.connect() as c:
        assert rows(c, select(db.employees))[0]["status"] == "submitted"


def test_approval_from_chat(client, monkeypatch):
    def model(req):
        arguments = json.dumps(
            {
                "operation": "employee.create",
                "input": {
                    "values": {
                        "name": "Someone",
                        "email": "someone@example.org",
                        "phone": "1234567890",
                    }
                },
            }
        )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "id": "review",
                                    "type": "function",
                                    "function": {
                                        "name": "propose_operation",
                                        "arguments": arguments,
                                    },
                                }
                            ]
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(
        app.state, "transport", httpx.MockTransport(model), raising=False
    )
    key = client.get("/api/conversation-home").json()["id"]
    path = "/api/conversations/" + key
    msg = client.post(path + "/turn", json={"text": "Add a person"}).json()["messages"][
        -1
    ]
    card = msg["data"][0]
    assert card["type"] == "action_proposal"
    assert (
        client.post("/api/actions/" + card["token"] + "/confirm", json={}).status_code
        == 200
    )
    assert client.get(path).json()["messages"][-1]["data"][0]["status"] == "completed"


def test_sheet(client, monkeypatch):
    import io
    from openpyxl import Workbook

    book = Workbook()
    ws = book.active
    ws.append(["Name", "Email", "Phone"])
    ws.append(["Sample", "sample@example.org", "1234"])
    ws.append(["Second", "sample@example.org", None])
    f = io.BytesIO()
    book.save(f)
    thread = client.get("/api/conversation-home").json()["id"]
    payload = dict(
        thread_id=thread,
        filename="new.xlsx",
        base64=base64.b64encode(f.getvalue()).decode(),
    )
    source = client.post("/api/uploads", json=payload).json()["id"]
    url = "/api/sheets/" + source
    assert client.get("/api/files/" + source).status_code == 403
    edit = dict(thread_id=thread, edits=[dict(row=1, column="phone", value="9876")])
    assert (
        client.post(
            url + "/revisions", json=edit, headers={"x-csrf-token": "wrong"}
        ).status_code
        == 403
    )
    key = client.post(url + "/revisions", json=edit).json()["id"]
    assert client.get(url).json()["rows"][1]["phone"] is None
    assert client.get("/api/sheets/" + key).json()["rows"][1]["phone"] == "9876"
    monkeypatch.setenv("GROQ_API_KEY", "synthetic")
    monkeypatch.setenv("GROQ_MODEL", "model")
    monkeypatch.setenv("GROQ_OUTPUT_TOKENS", "300")

    def model(req):
        body = json.loads(req.content)
        assert body["max_completion_tokens"] == 300 and "tools" not in body
        assert "sample@example.org" not in str(body)
        review = json.loads(body["messages"][-1]["content"])["context"]["sheet_review"]
        assert review["examples"] == [dict(row=2, missing=[], duplicate_email=True)]
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "Duplicate found"}}]}
        )

    monkeypatch.setattr(
        app.state, "transport", httpx.MockTransport(model), raising=False
    )
    r = client.post(
        "/api/conversations/" + thread + "/turn",
        json=dict(provider="groq", sheet_id=key, review_sheet=True, text="Review"),
    )
    assert r.json()["messages"][-1]["text"] == "Duplicate found"
    login(client, "employee")
    assert client.get(url).status_code == 404


def test_employee_panel(client, monkeypatch):
    token = add(client).json()["proposal"]
    assert client.post(f"/api/actions/{token}/confirm", json={}).is_success
    path = "/api/sheets/employees"
    assert client.get(path).json()["rows"][0]["name"] == "Sample"
    assert client.post(path, json={}).status_code == 405

    def model(req):
        last = json.loads(req.content)["messages"][-1]
        if last["role"] == "tool":
            assert json.loads(last["content"]) == {
                "panel": "employees",
                "read_only": True,
            }
            reply = {"content": "Your directory is open."}
        else:
            reply = {
                "tool_calls": [
                    {
                        "id": "a",
                        "type": "function",
                        "function": {"name": "open_employee_table", "arguments": "{}"},
                    }
                ]
            }
        return httpx.Response(200, json={"choices": [{"message": reply}]})

    monkeypatch.setattr(
        app.state, "transport", httpx.MockTransport(model), raising=False
    )
    key = client.get("/api/conversation-home").json()["id"]
    turn = client.post(
        f"/api/conversations/{key}/turn", json={"text": "Show employee table"}
    ).json()
    assert turn["open_sheet"] == "employees"
    last = turn["messages"][-1]
    assert last["text"] == "Your directory is open." and not last["data"]
    login(client, "employee")
    assert client.get(path).json()["rows"] == []
