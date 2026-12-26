"""FastAPI integration tests with a disposable database, simulated inference and synthetic accounts."""

import sqlite3, base64, json, httpx, pytest
from fastapi.testclient import TestClient
from main import app
from aido.identity.auth import ph, buckets
from aido.storage.database import select, rows, jobs


@pytest.fixture
def client(tmp_path, monkeypatch):
    buckets.clear()  # Each disposable database starts with fresh rate limits.
    path = tmp_path / "test.db"
    with sqlite3.connect(path) as c:
        c.executescript(open("tests/existing-sqlite.sql").read())
        for i, role in enumerate(["hr_admin", "employee", "owner", "hr_approver"]):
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
    from migrate import upgrade

    upgrade("sqlite:///" + str(path))
    with TestClient(app) as cl:
        login(cl, "owner")
        from aido.company.first_run import TEMPLATE
        import re
        values = iter(["Test Company","Test Road","Test Owner","Remote","HR","Lead","Lead to HR",
                       "owner","owner@example.org","hr_admin","hr_admin@example.org",
                       "hr_approver","hr_approver@example.org"])
        md = re.sub(r"\[[^\]]+\]", lambda _: next(values), TEMPLATE)
        setup = cl.post("/api/setup", json={"confirm": True, "markdown": md})
        assert setup.is_success, setup.text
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
    db = app.state.db
    with db.engine.connect() as c:
        prior = rows(c, select(db.employees))
    r = add(client)
    assert r.status_code == 200, r.text
    db = app.state.db
    with db.engine.connect() as c:
        assert rows(c, select(db.employees)) == prior and not rows(c, select(jobs))
    url = "/api/actions/" + r.json()["proposal"] + "/confirm"
    assert client.post(url, json={}, headers={"x-csrf-token": "bad"}).status_code == 403
    result = client.post(url, json={})
    assert result.status_code == 200, result.text
    assert client.post(url, json={}).status_code == 409
    with db.engine.connect() as c:
        assert len(rows(c, select(db.employees))) == len(prior) + 1
        assert len(rows(c, select(jobs))) == 1


def test_roles(client):
    key = add(client).json()["proposal"]
    login(client, "employee")
    assert add(client).status_code == 403
    assert client.post("/api/actions/" + key + "/confirm", json={}).status_code == 409


def test_identity_is_local(client, monkeypatch):
    def forbidden(request):
        pytest.fail("Authenticated identity should not require inference")
    monkeypatch.setattr(app.state, "transport", httpx.MockTransport(forbidden), raising=False)
    key = client.get("/api/chat").json()["id"]
    result = client.post(f"/api/chat?conversation_id={key}", json={"text": "Who am I?"})
    assert result.json()["messages"][-1]["text"] == "Signed in as hr_admin (hr admin)."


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
    key = client.get("/api/chat").json()["id"]
    url = "/api/chat?conversation_id=" + key
    r = client.post(url, json={"text": "Please retrieve my current profile"})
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
        key = c.execute(select(db.employees.c.id).where(db.employees.c.email == "person@example.org")).scalar_one()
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
        assert c.execute(select(db.employees.c.status).where(db.employees.c.id == key)).scalar_one() == "submitted"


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
    key = client.get("/api/chat").json()["id"]
    path = "/api/chat?conversation_id=" + key
    msg = client.post(path, json={"text": "Add a person"}).json()["messages"][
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
    thread = client.get("/api/chat").json()["id"]
    payload = dict(
        thread_id=thread,
        filename="new.xlsx",
        base64=base64.b64encode(f.getvalue()).decode(),
    )
    source = client.post("/api/uploads", json=payload).json()["id"]
    url = "/api/sheets/" + source
    assert client.get("/api/files/" + source).status_code == 403
    assert client.post(url + "/revisions", json={}).status_code in (404, 405)
    assert client.get(url).json()["rows"][1]["phone"] is None
    monkeypatch.setenv("GROQ_API_KEY", "synthetic")
    monkeypatch.setenv("GROQ_MODEL", "model")
    monkeypatch.setenv("GROQ_OUTPUT_TOKENS", "300")

    def model(req):
        body = json.loads(req.content)
        assert body["max_completion_tokens"] == 300 and "tools" not in body
        assert "sample@example.org" not in str(body)
        review = json.loads(body["messages"][-1]["content"])["context"]["sheet_review"]
        assert review["examples"] == [
            dict(row=2, missing=["phone"], duplicate_email=True)
        ]
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "Duplicate found"}}]}
        )

    monkeypatch.setattr(
        app.state, "transport", httpx.MockTransport(model), raising=False
    )
    r = client.post(
        "/api/chat?conversation_id=" + thread,
        json=dict(provider="groq", sheet_id=source, review_sheet=True, text="Review"),
    )
    assert r.json()["messages"][-1]["text"] == "Duplicate found"
    login(client, "employee")
    assert client.get(url).status_code == 404


def test_employee_panel(client, monkeypatch):
    token = add(client).json()["proposal"]
    assert client.post(f"/api/actions/{token}/confirm", json={}).is_success
    path = "/api/sheets/employees"
    assert [r["name"] for r in client.get(path).json()["rows"]].count("Sample") == 1
    assert client.post(path, json={}).status_code == 405

    def model(req):
        pytest.fail("Direct directory reads should not invoke a model")

    monkeypatch.setattr(
        app.state, "transport", httpx.MockTransport(model), raising=False
    )
    key = client.get("/api/chat").json()["id"]
    turn = client.post(
        f"/api/chat?conversation_id={key}", json={"text": "Show employee table"}
    ).json()
    assert turn["open_sheet"] == "employees"
    last = turn["messages"][-1]
    assert last["text"] == "Employee directory" and last["data"] == [
        {"type": "employee_panel"}
    ]
    login(client, "employee")
    assert client.get(path).json()["rows"] == []


def test_duplicate_workflow(client):
    key = add(client).json()["proposal"]
    assert client.post(f"/api/actions/{key}/confirm", json={}).is_success
    db = app.state.db
    with db.engine.connect() as c:
        employee = rows(c, select(db.employees))[0]
    b = dict(
        operation="workflow.start",
        input=dict(
            id=employee["id"], version=employee["version"], definition="onboarding"
        ),
    )
    result = client.post("/api/proposals", json=b)
    assert result.is_success, result.text
    key = result.json()["proposal"]
    assert client.post(f"/api/actions/{key}/confirm", json={}).is_success
    assert client.post("/api/proposals", json=b).status_code == 409


def test_policy_and_queries(client, monkeypatch):
    from sqlalchemy import event
    from aido.identity.policy import grant

    db = app.state.db
    count = []
    event.listen(db.engine, "before_cursor_execute", lambda *args: count.append(1))
    assert client.get("/api/schema").is_success
    assert len(count) <= 3
    user = dict(id="0", role="hr_admin", tenant="t")
    with db.engine.begin() as c:
        monkeypatch.setenv("POLICY_MODE", "enforce")
        assert not grant(db, c, user, "employees", "read")
        c.execute(
            db.policy.insert().values(
                id="scope",
                tenant_id="t",
                role="hr_admin",
                resource="employees",
                action="read",
                spec='{"scope":"self"}',
            )
        )
    with db.engine.begin() as c:
        count.clear()
        assert grant(db, c, user, "employees", "read", "0")
        for i in range(1, 31):
            assert not grant(db, c, user, "employees", "read", str(i))
        assert len(count) == 1
        c.execute(
            db.policy.insert().values(
                id="deny",
                tenant_id="t",
                role="*",
                resource="*",
                action="*",
                spec='{"effect":"deny"}',
            )
        )
    with db.engine.connect() as c:
        assert not grant(db, c, user, "employees", "read", "0")


def test_reopen_without_tool_call(client, monkeypatch):
    def model(req):
        pytest.fail("Reopening an authorized preview should not invoke the model")

    monkeypatch.setattr(
        app.state, "transport", httpx.MockTransport(model), raising=False
    )
    key = client.get("/api/chat").json()["id"]
    path = f"/api/chat?conversation_id={key}"
    for prompt in ["Open employee table", "Show it again", "Reopen the drawer"]:
        result = client.post(path, json={"text": prompt}).json()
        assert result.get("open_sheet") == "employees", result
        assert client.get(path).json()["messages"][-1]["data"] == [
            {"type": "employee_panel"}
        ]


def test_policy_rollout(client, monkeypatch):
    from seed_policy import seed
    from aido.intelligence.tools import catalog
    from aido.storage.repository import Repository
    from aido.storage.database import rules

    db = app.state.db

    def permissions():
        with db.engine.connect() as c:
            return {
                role: [
                    op["id"]
                    for op in catalog(
                        Repository(db, c, dict(id="0", tenant="t", role=role))
                    )["operations"]
                ]
                for role in {
                    role
                    for spec in rules["operations"].values()
                    for role in spec["roles"]
                }
            }

    before = permissions()
    seed(db, "t")
    monkeypatch.setenv("POLICY_MODE", "enforce")
    assert before == permissions()
    with pytest.raises(ValueError):
        seed(db, "t")


def test_upgrade_safe_twice(client):
    from migrate import upgrade

    upgrade(str(app.state.db.engine.url))
    assert client.get("/api/auth/session").is_success


def test_database_upgrade_preserves_existing_threads(tmp_path):
    from migrate import upgrade

    path = tmp_path / "prior.db"
    with sqlite3.connect(path) as c:
        c.executescript(open("tests/existing-sqlite.sql").read())
        c.execute(
            "CREATE TABLE aido_py_threads(id TEXT PRIMARY KEY, tenant TEXT, actor TEXT, lease INTEGER, run TEXT)"
        )
        c.execute("INSERT INTO aido_py_threads VALUES('chat','t','a',0,NULL)")
    upgrade("sqlite:///" + str(path))
    with sqlite3.connect(path) as c:
        assert c.execute("SELECT id,created FROM aido_py_threads").fetchone() == (
            "chat",
            0,
        )


def test_owner_hr_setup(client):
    login(client, "owner")
    assert client.get("/api/hr/documents").status_code == 403
    assert add(client).status_code == 403
    editor = client.get("/api/setup").json()
    text = editor["template"].replace("Owners also manage HR: No", "Owners also manage HR: Yes")
    # The wizard submits headings and fields without helper sentences.
    text = "\n".join(line for line in text.splitlines() if line.startswith("## ") or ":" in line)
    body = {"markdown": text, "revision": editor["revision"]}
    assert client.post("/api/setup", json=body).json()["invites"] == []
    assert client.post("/api/setup", json={**body, "confirm": True}).is_success
    assert client.get("/api/hr/documents").is_success
    assert add(client).is_success


def test_cache_page_and_logout(client):
    from aido.storage.database import messages
    db = app.state.db
    cache = app.state.conversation_cache
    key = client.get("/api/chat").json()["id"]
    url = f"/api/chat?conversation_id={key}"
    result = client.post(url, json={"text":"Who am I?"}).json()
    assert client.get(url).json() == result
    assert cache.get(("t","0",key))
    assert not cache.get(("other","0",key))
    assert not cache.get(("t","1",key))
    with db.engine.begin() as conn:
        conn.execute(messages.insert(), [
            dict(thread=key, actor="0", tenant="t", role="user",
                 payload=json.dumps({"text":str(i),"data":[]})) for i in range(44)])
    latest = client.get(url).json()
    assert len(latest["messages"]) == 40 and latest["messages"][-1]["text"] == "43"
    earlier = client.get(url,params={"cursor":latest["next_cursor"]}).json()
    assert len(earlier["messages"]) == 6
    assert client.post("/api/auth/logout",json={}).is_success
    assert not cache.entries


def test_cache_bounds():
    from aido.conversation.chat import HistoryCache
    from types import SimpleNamespace
    cache = HistoryCache(capacity=1, max_bytes=128)
    data = [SimpleNamespace(payload='{"text":"hello","data":[]}')]
    cache.put("a", data)
    cache.put("b", data)
    assert not cache.get("a") and cache.get("b")
    for payload in ({"invite_state":{"email":"private"}}, {"text":"x"*150},
                    {"data":[{"type":"action_proposal"}]}):
        cache.put("b", [SimpleNamespace(payload=json.dumps(payload))])
        assert not cache.get("b")
    cache.ttl = 0
    cache.put("b",data)
    assert not cache.get("b")


def test_registered_commands_and_swagger():
    from aido.workflows.operations import Plan
    from aido.storage.database import rules
    declared = {step["command"] for spec in rules["operations"].values() for step in spec["steps"]}
    assert declared == set(Plan.COMMANDS) | {"operation.sequence"}
    schema = app.openapi()
    assert "LoginRequest" in schema["components"]["schemas"]
    assert "MessageRequest" in schema["components"]["schemas"]
    assert all("tags" in method for path, routes in schema["paths"].items()
               if path.startswith("/api/") for method in routes.values())


def test_failed_inference_releases_lease(client, monkeypatch):
    from aido.storage.database import threads
    def fail(*args):
        raise RuntimeError("unavailable")
    monkeypatch.setattr("aido.conversation.chat.run",fail)
    key = client.get("/api/chat").json()["id"]
    with pytest.raises(RuntimeError,match="unavailable"):
        client.post(f"/api/chat?conversation_id={key}",json={"text":"Hello"})
    with app.state.db.engine.connect() as conn:
        assert conn.scalar(select(threads.c.lease).where(threads.c.id == key)) == 0


def test_chat_start_and_resume(client):
    """Load history on first access and preserve access to earlier private chats."""
    first = client.get("/api/chat").json()
    assert "messages" in first
    assert client.get("/api/chat").json()["id"] == first["id"]
    fresh = client.post("/api/chat", json={"action": "new"}).json()
    assert fresh["id"] != first["id"] and fresh["messages"] == []
    assert client.get("/api/chat", params={"conversation_id": first["id"]}).json() == first
    assert client.post("/api/chat", json={"text": "Missing thread"}).status_code == 422


def test_setup_review_boundary(client, monkeypatch):
    """Reject unreviewed edits and validate generated forms without committing them."""
    login(client, "owner")
    editor = client.get("/api/setup").json()
    history = client.get("/api/setup?history=true").json()
    assert isinstance(history, list)
    body = dict(markdown=editor["template"], revision=editor["revision"], request="Add a field")
    assert client.post("/api/setup", json={**body, "confirm": True}).status_code == 422
    monkeypatch.setattr("aido.company.schema_agent.propose_schema", lambda req, draft: {"markdown": draft.markdown})
    preview = client.post("/api/setup", json=body).json()
    assert preview["markdown"] == body["markdown"] and "invites" in preview
    assert client.get("/api/setup?history=true").json() == history
