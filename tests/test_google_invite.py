"""First Google login for an invited owner, using synthetic claims and a disposable DB."""

from urllib.parse import urlparse, parse_qs
from aido.identity import auth
import httpx
from main import app
from test_api import client, login


def test_gmail_invitation(client, monkeypatch):
    db = app.state.db
    with db.engine.begin() as c:
        c.execute(
            db.users.update()
            .where(db.users.c.id == "0")
            .values(role="super_admin", email="super_admin@example.org")
        )
    login(client, "super_admin")
    monkeypatch.setattr(auth, "google", True)
    monkeypatch.setattr(
        auth.httpx,
        "post",
        lambda *a, **k: httpx.Response(
            200,
            request=httpx.Request("POST", "https://example.org"),
            json={"id_token": "fake"},
        ),
    )

    def callback(email, verified=True):
        r = client.get("/api/auth/google/start", follow_redirects=False)
        q = parse_qs(urlparse(r.headers["location"]).query)
        monkeypatch.setattr(
            auth,
            "verify_oauth2_token",
            lambda *a, **k: dict(
                email=email, sub="fake", email_verified=verified, nonce=q["nonce"][0]
            ),
        )
        return client.get(
            "/api/auth/google/callback",
            params=dict(code="test", state=q["state"][0]),
            follow_redirects=False,
        )

    email = "synthetic.invitee@gmail.com"
    token = client.post(
        "/api/proposals",
        json={"operation": "invite.owner", "input": {"name": "Test", "email": email}},
    ).json()["proposal"]
    assert callback(email).status_code == 403
    assert client.post(f"/api/actions/{token}/confirm", json={}).is_success
    client.cookies.clear()
    assert callback("another.user@gmail.com").status_code == 403
    assert callback(email, False).status_code == 403
    assert callback(email).status_code == 303
    user = client.get("/api/auth/session").json()["user"]
    assert (
        user["role"] == "owner" and not user["must_change"] and not user["has_password"]
    )
    assert callback(email).status_code == 303
