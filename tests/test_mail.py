"""Exercise owner invitation and resend without contacting Gmail."""
import base64
from email import message_from_bytes
import httpx
from aido.identity import accounts
from aido.storage.database import jobs, select
from main import app
from test_api import client, login


def test_owner_and_resend(client, monkeypatch):
    db = app.state.db
    with db.engine.begin() as c:
        c.execute(db.users.update().where(db.users.c.id == "0").values(
            role="super_admin", email="super_admin@example.org"))
    login(client, "super_admin")
    monkeypatch.setattr("main.deliver", accounts.deliver)
    for key in ("SMTP_HOST", "SMTP_FROM"):
        monkeypatch.delenv(key)
    for key in ("GMAIL_CLIENT_ID", "GMAIL_CLIENT_SECRET", "GMAIL_REFRESH_TOKEN"):
        monkeypatch.setenv(key, "fake")
    monkeypatch.setenv("INVITE_FROM", "admin@example.org")
    monkeypatch.setenv("MAIL_TRANSPORT", "gmail_api")
    sent = []

    def post(url, **kwargs):
        request = httpx.Request("POST", url)
        if url.endswith("/token"):
            return httpx.Response(200, request=request, json={"access_token":"fake"})
        assert url == "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
        assert kwargs["headers"]["Authorization"] == "Bearer fake"
        sent.append(message_from_bytes(base64.urlsafe_b64decode(kwargs["json"]["raw"])))
        return httpx.Response(200, request=request, json={"id":"ack"})

    monkeypatch.setattr(accounts.httpx, "post", post)
    def confirm(operation, values):
        before = len(sent)
        r = client.post("/api/proposals", json={"operation":operation,"input":values})
        assert r.is_success, r.text
        assert len(sent) == before
        token = r.json()["proposal"]
        assert client.post(f"/api/actions/{token}/confirm",json={}).is_success
        assert len(sent)==before+1

    address = "new-owner@example.org"
    confirm("invite.owner", {"name":"Test Owner","email":address})
    with db.engine.connect() as c:
        key = c.scalar(select(db.users.c.id).where(db.users.c.email==address))
    confirm("account.resend", {"id":key})
    assert [m["To"] for m in sent]==[address,address]
    with db.engine.connect() as c:
        assert c.scalars(select(jobs.c.status)).all()==["sent","sent"]


def test_mail_error():
    response = httpx.Response(403,request=httpx.Request("POST","https://example.org"),
        json={"error":{"details":[{"reason":"ACCESS_TOKEN_SCOPE_INSUFFICIENT"}]}})
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        assert accounts.mail_failure(exc)=="ACCESS_TOKEN_SCOPE_INSUFFICIENT"
