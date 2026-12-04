import json
import time
from urllib.parse import urlparse, parse_qs
import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app.repositories import feature_schema
from app.repositories.database import connection
from app.services import invitations, google_login
from app.security.policy import authorize_invitation, INVITE_ROLES
from tests.test_company_roleplays import isolate_external_services, world


@pytest.fixture
def google_world(world, monkeypatch):
    w = world
    sa, owner, tid = w.company("google")
    hr = w.hr(owner, "google")
    monkeypatch.setenv("FEATURE_GOOGLE_LOGIN", "true")
    monkeypatch.setenv("APP_URL", "https://testserver")
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "synthetic-secret")
    monkeypatch.setenv("GOOGLE_REDIRECT_URI", "https://testserver/api/auth/google/callback")
    feature_schema.initialize()
    from app.api.google_login import router

    w.client.app.include_router(router)
    monkeypatch.setattr(invitations, "send_link", lambda *a: False)
    return w, sa, owner, hr, tid


def new_invite(ctx, email="google-new@example.org"):
    w, sa, owner, hr, tid = ctx
    r = hr.post(
        "/api/onboarding/employees",
        json={"name": "Google Person", "email": email, "phone": "9876543210"},
    )
    assert r.status_code == 200, r.text
    item = r.json()["invitations"][0]
    return item, parse_qs(urlparse(item["invite_link"]).query)["invite"][0]


def browser(ctx):
    return TestClient(
        ctx[0].client.app, base_url="https://testserver", client=("203.0.113.220", 50000)
    )


def open_invite(ctx, token):
    b = browser(ctx)
    r = b.post("/api/auth/invites/validate", json={"token": token})
    assert r.status_code == 200, r.text
    b.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    assert (
        "secure" in r.headers["set-cookie"].lower()
        and "httponly" in r.headers["set-cookie"].lower()
    )
    return b


@pytest.mark.parametrize("role", ["super_admin", "owner", "hr_admin", "employee"])
@pytest.mark.parametrize("target", ["super_admin", "owner", "hr_admin", "employee"])
def test_invitation_hierarchy_every_cell(role, target):
    actor = {"role": role, "id": "u", "tenant_id": "t", "must_change": False}
    if target in INVITE_ROLES[role]:
        authorize_invitation(actor, target, "t")
        with pytest.raises(HTTPException) as e:
            authorize_invitation(actor, target, "foreign")
        assert e.value.status_code == 404
    else:
        with pytest.raises(HTTPException) as e:
            authorize_invitation(actor, target, "t")
        assert e.value.status_code == 403


def test_invited_password_single_use_hash_only_and_restricted_session(google_world):
    item, token = new_invite(google_world)
    with connection() as db:
        record = db.execute("SELECT * FROM user_invitations").fetchone()
        assert record["token_hash"] == invitations.hashed(token) and token not in str(dict(record))
        assert record["expires_at"] - record["created_at"] == 72 * 3600
    b = open_invite(google_world, token)
    result = b.post("/api/auth/invites/password", json={"password": "Chosen-password-123"})
    assert result.status_code == 200, result.text
    assert b.get("/api/auth/session").json()["user"]["restricted"] is True
    assert b.get("/api/onboarding/me").status_code == 200
    assert b.get("/api/conversations").status_code == 403
    assert (
        browser(google_world).post("/api/auth/invites/validate", json={"token": token}).status_code
        == 401
    )
    returned = browser(google_world).post(
        "/api/auth/login",
        json={"email": "google-new@example.org", "password": "Chosen-password-123"},
    )
    assert returned.status_code == 200, returned.text


def test_resend_expiry_and_unknown_tokens(google_world):
    item, old = new_invite(google_world)
    r = google_world[3].post("/api/onboarding/employees/" + item["id"] + "/resend")
    assert r.status_code == 200, r.text
    new = parse_qs(urlparse(r.json()["invitations"][0]["invite_link"]).query)["invite"][0]
    assert new != old
    assert (
        browser(google_world).post("/api/auth/invites/validate", json={"token": old}).status_code
        == 401
    )
    with connection() as db:
        db.execute(
            "UPDATE user_invitations SET expires_at=0 WHERE token_hash=?",
            (invitations.hashed(new),),
        )
    for token in (new, "x" * 43):
        assert (
            browser(google_world)
            .post("/api/auth/invites/validate", json={"token": token})
            .status_code
            == 401
        )


@pytest.fixture
def signing_key():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    jwk.update(kid="test-key", alg="RS256", use="sig")
    return key, jwk


def claims(email="google-new@example.org", nonce="nonce", **extra):
    return {
        "sub": "subject-123",
        "iss": "https://accounts.google.com",
        "aud": "client-id",
        "exp": int(time.time()) + 600,
        "iat": int(time.time()),
        "email": email,
        "email_verified": True,
        "nonce": nonce,
        **extra,
    }


def signed(signing_key, info):
    return jwt.encode(info, signing_key[0], algorithm="RS256", headers={"kid": "test-key"})


@pytest.mark.parametrize(
    "change",
    [
        {"aud": "wrong"},
        {"nonce": "wrong"},
        {"iss": "https://evil.invalid"},
        {"email_verified": False},
        {"exp": 1},
        {"sub": ""},
    ],
)
def test_signed_tokens_reject_wrong_claims(google_world, monkeypatch, signing_key, change):
    monkeypatch.setattr(
        google_login.httpx,
        "get",
        lambda *a, **k: httpx.Response(200, json={"keys": [signing_key[1]]}),
    )
    with pytest.raises(HTTPException) as e:
        google_login.verify_token(signed(signing_key, claims(**change)), "nonce")
    assert e.value.status_code == 401


def test_google_matching_invite_pkce_replay_and_cookie(google_world, monkeypatch, signing_key):
    _, token = new_invite(google_world)
    b = open_invite(google_world, token)
    start = b.get("/api/auth/google/start", follow_redirects=False)
    assert start.status_code == 302
    assert "samesite=lax" in start.headers["set-cookie"].lower()
    params = parse_qs(urlparse(start.headers["location"]).query)
    assert params["code_challenge_method"] == ["S256"]
    monkeypatch.setattr(
        google_login.httpx,
        "get",
        lambda *a, **k: httpx.Response(200, json={"keys": [signing_key[1]]}),
    )

    def exchange(url, **kwargs):
        assert url == google_login.TOKEN and kwargs["data"]["grant_type"] == "authorization_code"
        verifier = kwargs["data"]["code_verifier"]
        import base64, hashlib

        assert (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
            == params["code_challenge"][0]
        )
        return httpx.Response(
            200,
            json={"id_token": signed(signing_key, claims(nonce=params["nonce"][0]))},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(google_login.httpx, "post", exchange)
    result = b.get(
        "/api/auth/google/callback",
        params={"state": params["state"][0], "code": "synthetic-code"},
        follow_redirects=False,
    )
    assert result.status_code == 303 and result.headers["location"] == "/"
    assert b.get("/api/auth/session").json()["user"]["role"] == "employee"
    with connection() as db:
        assert (
            db.execute("SELECT subject FROM user_identities").fetchone()["subject"] == "subject-123"
        )
        assert db.execute("SELECT used_at FROM user_invitations").fetchone()["used_at"] is not None
    replay = b.get(
        "/api/auth/google/callback",
        params={"state": params["state"][0], "code": "synthetic-code"},
        follow_redirects=False,
    )
    assert replay.headers["location"].startswith("/login?error=")


def test_google_email_mismatch_does_not_consume_invite_and_unknown_account_denied(google_world):
    _, token = new_invite(google_world)
    b = open_invite(google_world, token)
    from starlette.responses import Response

    raw = b.cookies.get("aido_invite_claim")
    with pytest.raises(HTTPException) as e:
        google_login.authenticate(claims(email="someone-else@example.org"), Response(), raw)
    assert e.value.status_code == 403
    with connection() as db:
        assert db.execute("SELECT used_at FROM user_invitations").fetchone()["used_at"] is None
    with pytest.raises(HTTPException):
        google_login.authenticate(claims(email="unknown@example.org"), Response())
    with connection() as db:
        assert db.execute("SELECT count(*) AS n FROM user_identities").fetchone()["n"] == 0


def test_google_sub_cannot_rebind_and_offboarding_denies(google_world):
    _, token = new_invite(google_world)
    b = open_invite(google_world, token)
    from starlette.responses import Response

    google_login.authenticate(claims(), Response(), b.cookies.get("aido_invite_claim"))
    with pytest.raises(HTTPException):
        google_login.authenticate(claims(sub="other-subject"), Response())
    with connection() as db:
        db.execute(
            "UPDATE users SET status_reason='offboarded',employment_status='inactive' WHERE email='google-new@example.org'"
        )
    with pytest.raises(HTTPException):
        google_login.authenticate(claims(), Response())


def test_super_admin_google_requires_env_address_and_existing_account(google_world, monkeypatch):
    from starlette.responses import Response

    email = google_world[1].get("/api/auth/session").json()["user"]["email"]
    monkeypatch.setenv("SUPER_ADMIN_EMAIL", "different@example.org")
    with pytest.raises(HTTPException):
        google_login.authenticate(claims(email=email, sub="admin-sub"), Response())
    monkeypatch.setenv("SUPER_ADMIN_EMAIL", email)
    assert "csrf_token" in google_login.authenticate(
        claims(email=email, sub="admin-sub"), Response()
    )


def test_wrong_signature_state_and_nonce_never_create_identity(
    google_world, monkeypatch, signing_key
):
    monkeypatch.setattr(
        google_login.httpx,
        "get",
        lambda *a, **k: httpx.Response(200, json={"keys": [signing_key[1]]}),
    )
    foreign = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    raw = jwt.encode(claims(), foreign, algorithm="RS256", headers={"kid": "test-key"})
    with pytest.raises(HTTPException):
        google_login.verify_token(raw, "nonce")
    from starlette.responses import Response

    with pytest.raises(HTTPException):
        google_login.callback("code", "made-up", "bad-cookie", Response())
    with connection() as db:
        assert db.execute("SELECT count(*) AS n FROM user_identities").fetchone()["n"] == 0


def test_fallback_invitation_link_is_not_stored_in_chat(google_world):
    w, sa, owner, hr, tid = google_world
    draft = w.chat(hr, "Add employee", action="add")["messages"][-1]["data"]
    proposal = w.chat(
        hr,
        "Review",
        action="add",
        draft_id=draft["id"],
        fields={"name": "One Time", "email": "one-time@example.org", "phone": "9876543210"},
    )
    result = w.confirm(hr, proposal)
    data = result["messages"][-1]["data"]
    assert data["invitations"][0]["invite_link"].startswith("https://testserver/login?invite=")
    latest = hr.get("/api/conversations/" + result["id"]).json()
    assert "invite_link" not in json.dumps(latest)


def test_link_by_subject_survives_provider_email_change(google_world):
    _, token = new_invite(google_world)
    b = open_invite(google_world, token)
    from starlette.responses import Response

    google_login.authenticate(claims(), Response(), b.cookies.get("aido_invite_claim"))
    assert "csrf_token" in google_login.authenticate(
        claims(email="new-provider-address@example.org"), Response()
    )


def test_unlink_requires_password_and_rate_limit_is_enforced(google_world):
    _, token = new_invite(google_world)
    b = open_invite(google_world, token)
    from starlette.responses import Response

    response = Response()
    google_login.authenticate(claims(), response, b.cookies.get("aido_invite_claim"))
    raw_session = response.headers["set-cookie"].split("session=", 1)[1].split(";", 1)[0]
    b.cookies.set("session", raw_session, domain="testserver.local", path="/")
    session = b.get("/api/auth/session")
    assert session.status_code == 200, session.text
    b.headers["X-CSRF-Token"] = session.json()["csrf_token"]
    proposal = b.post("/api/auth/google/unlink/preview")
    assert proposal.status_code == 200, proposal.text
    assert (
        b.post(
            "/api/auth/google/unlink/confirm",
            json={"confirmation_id": proposal.json()["confirmation_id"]},
        ).status_code
        == 409
    )
    assert (
        b.post("/api/auth/password/create", json={"password": "New-password-123"}).status_code
        == 200
    )
    # Creating a password revokes every existing session.
    assert b.get("/api/auth/session").status_code == 401
    item2, token2 = new_invite(google_world, "rate-target@example.org")
    assert (
        google_world[3].post("/api/onboarding/employees/" + item2["id"] + "/resend").status_code
        == 200
    )
    assert (
        google_world[3].post("/api/onboarding/employees/" + item2["id"] + "/resend").status_code
        == 200
    )
    assert (
        google_world[3].post("/api/onboarding/employees/" + item2["id"] + "/resend").status_code
        == 429
    )


def test_explicit_link_uses_same_origin_continuation_without_relaxing_strict_session(google_world, monkeypatch):
    from app.core.auth import digest
    w, sa, owner, hr, tid = google_world
    actor = owner.get('/api/auth/session').json()['user']
    raw = owner.cookies.get('session')
    url, cookie = google_login.start(link_user=actor['id'], link_session=digest(raw))
    state = parse_qs(urlparse(url).query)['state'][0]
    b = browser(google_world)
    b.cookies.set('aido_oauth_state', cookie, domain='testserver.local', path='/api/auth/google')
    landing = b.get('/api/auth/google/callback',params={'state':state,'code':'stub-code'},follow_redirects=False)
    assert landing.status_code == 200 and '/api/auth/google/continue.js' in landing.text
    with connection() as db:
        assert db.execute('SELECT used FROM oauth_login_states WHERE state_hash=?',(invitations.hashed(state),)).fetchone()['used']==0
    b.cookies.set('session',raw,domain='testserver.local',path='/')
    monkeypatch.setattr(google_login.httpx,'post',lambda url,**kw:httpx.Response(200,json={'id_token':'stub'},request=httpx.Request('POST',url)))
    monkeypatch.setattr(google_login,'verify_token',lambda token,nonce:{'sub':'linked-owner-sub','email':actor['email'],'email_verified':True})
    complete=b.post('/api/auth/google/complete',json={'state':state,'code':'stub-code'})
    assert complete.status_code==200 and complete.json()['next']=='/'
    assert 'samesite=strict' in complete.headers['set-cookie'].lower()
    with connection() as db:
        assert db.execute("SELECT user_id FROM user_identities WHERE subject='linked-owner-sub'").fetchone()['user_id']==actor['id']
    assert b.get('/api/auth/google/continue.js').status_code==200
