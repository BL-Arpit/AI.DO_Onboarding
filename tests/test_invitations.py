"""Invitation routing, approvals and recovery with no live model or mail."""

from test_api import client, login
from main import app
from database import select, reviews, jobs
import pytest


@pytest.fixture
def owner_chat(client, monkeypatch):
    db = app.state.db
    with db.engine.begin() as c:
        c.execute(
            db.users.update()
            .where(db.users.c.id == "0")
            .values(role="super_admin", email="super_admin@example.org")
        )
    login(client, "super_admin")
    monkeypatch.setattr(
        "chat.run", lambda *a, **k: pytest.fail("unexpected model call")
    )
    path = (
        "/api/conversations/"
        + client.get("/api/conversation-home").json()["id"]
        + "/turn"
    )

    def send(text, **kwargs):
        r = client.post(path, json=dict(text=text, **kwargs))
        assert r.is_success, r.text
        assert not r.json().get("open_sheet")
        return r.json()["messages"][-1]

    return send


def test_owner_invite(client, owner_chat):
    send = owner_chat
    assert "email" in send("invite owner")["text"]
    assert "Taylor" in send("Taylor Reed")["text"]
    card = send("taylor@example.org")["data"][0]
    assert card["invite"] == dict(
        name="Taylor Reed", email="taylor@example.org", role="owner"
    )
    for prompt in ["invite owner", "confirm as owner", "yes"]:
        assert "Confirm" in send(prompt)["text"]
    db = app.state.db
    with db.engine.connect() as c:
        assert not c.scalar(select(jobs.c.id))
        assert len(c.execute(select(reviews.c.id).where(reviews.c.status == "pending")).all()) == 1
    assert client.post("/api/actions/" + card["token"] + "/confirm", json={}).is_success
    assert "already confirmed" in send("yes")["text"]


def test_correct_invitation(client, owner_chat):
    first = owner_chat("Invite owner Taylor Reed, taylor@example.org")["data"][0]
    new = owner_chat("Name is Taylor Lee, email is lee@example.org")["data"][0]
    assert new["invite"]["name"] == "Taylor Lee"
    assert (
        client.post("/api/actions/" + first["token"] + "/confirm", json={}).status_code
        == 409
    )


def test_email_first(client, owner_chat):
    assert "name" in owner_chat("invite owner test@example.org")["text"]
    assert owner_chat("Test User")["data"][0]["invite"]["email"] == "test@example.org"


def test_role_check(client):
    key = client.get("/api/conversation-home").json()["id"]
    assert (
        client.post(
            "/api/conversations/" + key + "/turn", json={"text": "Invite owner"}
        ).status_code
        == 403
    )


def test_configure_existing_company(owner_chat):
    owner_chat("Configure Example", action="configure_company")
    message = owner_chat("Taylor Reed , taylor@example.org")
    assert message["data"][0]["invite"]["email"] == "taylor@example.org"
    assert not owner_chat("show me")["data"]
    assert not owner_chat("invite owner")["data"]
