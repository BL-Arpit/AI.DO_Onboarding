"""Password and Google login, server-side sessions and CSRF protection."""

from aido.observability import telemetry as obs
from aido.company import first_run
from pydantic import BaseModel, Field


import base64, hashlib, secrets, threading, urllib.parse
from collections import OrderedDict, deque
import httpx, bcrypt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from fastapi import APIRouter, Request, Response
from fastapi.responses import RedirectResponse
from google.oauth2.id_token import verify_oauth2_token
from google.auth.transport.requests import Request as GoogleRequest
import os
import sqlalchemy as sa
from sqlalchemy import select
from fastapi import HTTPException
from aido.storage.database import (
    audit,
    decode,
    reviews,
    log,
    links,
    now,
    one,
    require,
    sessions,
    sha,
    states,
    uid,
)

router = APIRouter(tags=["Authentication"])
ph = PasswordHasher(memory_cost=19456, time_cost=2, parallelism=1)
origin = (
    os.getenv("APP_URL") or os.getenv("RENDER_EXTERNAL_URL") or "http://localhost:8000"
).rstrip("/")
secure = origin.startswith("https://")
client = os.getenv("GOOGLE_CLIENT_ID")
secret = os.getenv("GOOGLE_CLIENT_SECRET")
google = bool(
    client
    and secret
    and os.getenv("FEATURE_GOOGLE_LOGIN", "true").lower() not in ("0", "false")
)
callback = origin + "/api/auth/google/callback"
dummy_hash = ph.hash(secrets.token_hex(32))
buckets = OrderedDict()
lock = threading.Lock()


def throttle(key, limit=15):
    """Limit attempts per key within this process and reject excess requests."""
    with lock:
        cutoff = now() - 60
        while buckets and next(iter(buckets.values()))[-1] < cutoff:
            buckets.popitem(last=False)
        require(key in buckets or len(buckets) < 8192, "Please retry later.", 429)
        q = buckets.setdefault(key, deque())
        buckets.move_to_end(key)
        while q and q[0] < cutoff:
            q.popleft()
        require(len(q) < limit, "Too many requests. Try again in a minute.", 429)
        q.append(now())


def check(p, h):
    """Verify current or legacy password hashes and treat malformed hashes as failed logins."""
    try:
        if h.startswith("$argon2"):
            return ph.verify(h, p)
        if h.startswith("$2"):
            return bcrypt.checkpw(p.encode(), h.encode())
        salt, digest = h.split(":")
        return secrets.compare_digest(
            hashlib.scrypt(
                p.encode(), salt=salt.encode(), n=16384, r=8, p=1, dklen=64
            ).hex(),
            digest,
        )
    except (ValueError, VerificationError, InvalidHashError, AttributeError, TypeError):
        return False


def public(a):
    """Select the identity fields that may be returned to the browser."""
    return {
        **{k: a[k] for k in ("id", "tenant", "role", "email", "name", "must_change")},
        "tenant_id": a["tenant"],
        "has_password": a["password"] != "!google-only!",
    }


def issue(c, a, response):
    """Create a version-bound session and set its cookie on the response."""
    token, csrf = uid() + uid(), uid() + uid()
    c.execute(sessions.delete().where(sessions.c.expires < now()))
    c.execute(
        sessions.insert().values(
            id=sha(token),
            tenant=a["tenant"],
            actor=a["id"],
            csrf=csrf,
            version=a["version"],
            expires=now() + 28800,
        )
    )
    response.set_cookie(
        "session", token, httponly=True, secure=secure, samesite="lax", max_age=28800
    )
    return dict(user=public(a), csrf_token=csrf)


def actor(req, c, allow_change=False, *, preload=None):
    """Validate the session, tenant and write token before enforcing setup and password requirements."""
    db = req.app.state.db
    s = one(
        c,
        select(db.users, sessions.c.csrf.label("_csrf"))
        .join_from(sessions, db.users, db.users.c.id == sessions.c.actor)
        .where(
            ~sa.cast(db.users.c.disabled, sa.Boolean),
            db.users.c[db.version] == sessions.c.version,
            db.users.c[db.tenant] == sessions.c.tenant,
            sessions.c.id == sha(req.cookies.get("session", "")),
            sessions.c.expires > now(),
        ),
    )
    require(s, "Please sign in.", 401)
    row = s
    if req.method != "GET":
        require(
            secrets.compare_digest(
                req.headers.get("x-csrf-token", "").encode(), s._csrf.encode()
            ),
            "Invalid CSRF token.",
        )
    require(
        allow_change or not row.must_change, "Change your temporary password first."
    )
    a = dict(db.identity(row), csrf=s._csrf)
    if not allow_change:
        require(first_run.complete(c, a["tenant"], preload=preload), "Complete company setup first.", 409)
    return a


@router.get("/api/features")
def features():
    """Tell the login screen whether Google sign-in is configured."""
    return {"FEATURE_GOOGLE_LOGIN": google}


class LoginRequest(BaseModel):
    """Credentials for an existing user."""
    email: str = Field(examples=["admin@example.com"])
    password: str = Field(repr=False, json_schema_extra={"format": "password"})


class PasswordChange(BaseModel):
    old_password: str = Field(repr=False)
    new_password: str = Field(min_length=12, max_length=256, repr=False)


@router.post("/api/auth/login")
@obs.traced("auth.login")
def login(req: Request, res: Response, credentials: LoginRequest):
    """Start a session and return its CSRF token."""
    email = credentials.email.strip().lower()
    throttle("ip" + req.client.host, 45)
    throttle("email" + sha(email))
    db = req.app.state.db
    with db.engine.begin() as c:
        r = one(c, select(db.users).where(sa.func.lower(db.users.c.email) == email))
        valid = check(
            credentials.password,
            (
                r.password
                if r and r.password and r.password != "!google-only!"
                else dummy_hash
            ),
        )
        if (
            valid
            and r
            and not r.disabled
            and (
                not r.get("temp_expires") or not r.must_change or r.temp_expires > now()
            )
        ):
            if not r.password.startswith("$argon2"):
                c.execute(
                    db.users.update()
                    .where(db.users.c.id == r.id, db.users.c.password == r.password)
                    .values(password=ph.hash(credentials.password))
                )
            return issue(c, db.identity(r), res)
        obs.annotate(login_failed=True)
        log(
            c,
            db.identity(r) if r else {"id": "unknown", "tenant": "unknown"},
            "login.failed",
            {},
        )
    raise HTTPException(401, "Invalid credentials.")


@router.get("/api/auth/session")
@obs.traced("auth.session")
def session(req: Request):
    """Return the signed-in user, CSRF token and setup state visible to this account."""
    with req.app.state.db.engine.connect() as c:
        a = actor(req, c, True)
        result = dict(user=public(a), csrf_token=a["csrf"])
        if not a["must_change"] and not first_run.complete(c, a["tenant"]):
            admin = first_run.can_setup(c, req.app.state.db, a)
            result["setup"] = {"template": first_run.TEMPLATE if admin else None}
        return result


@router.post("/api/auth/logout")
@obs.traced("auth.logout")
def logout(req: Request, res: Response):
    """Revoke the session, evict the user's conversation pages and clear the cookie."""
    with req.app.state.db.engine.begin() as c:
        user = actor(req, c, True)
        c.execute(sessions.delete().where(sessions.c.id == sha(req.cookies["session"])))
    req.app.state.conversation_cache.discard(user)
    res.delete_cookie("session")
    return {"ok": True}


@router.post("/api/auth/password")
@obs.traced("auth.password")
def password(req: Request, change: PasswordChange):
    """Verify the previous password and invalidate outstanding sessions."""
    db = req.app.state.db
    with db.engine.begin() as c:
        a = actor(req, c, True)
        require(
            check(change.old_password, a["password"]),
            "Incorrect current password.",
        )
        p = change.new_password
        require(
            p != change.old_password,
            "Choose a different 12–256 character password.",
            422,
        )
        require(
            c.execute(
                db.users.update()
                .where(db.users.c.id == a["id"], db.users.c[db.version] == a["version"])
                .values(
                    **{
                        "password": ph.hash(p),
                        "must_change": 0,
                        db.version: a["version"] + 1,
                    }
                )
            ).rowcount
            == 1,
            "Account changed.",
            409,
        )
    return {"ok": True}


@router.get("/api/auth/google/start")
@obs.traced("oauth.start")
def start(req: Request):
    """Start Google authorization and bind the callback to a fresh state value."""
    require(google, "Google login is disabled.", 503)
    throttle("google" + req.client.host)
    state, nonce, verifier = uid() + uid(), uid(), secrets.token_urlsafe(48)
    with req.app.state.db.engine.begin() as c:
        c.execute(states.delete().where(states.c.expires < now()))
        c.execute(
            states.insert().values(
                id=sha(state), nonce=nonce, verifier=verifier, expires=now() + 300
            )
        )
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .decode()
        .rstrip("=")
    )
    params = dict(
        client_id=client,
        redirect_uri=callback,
        response_type="code",
        scope="openid email profile",
        state=state,
        nonce=nonce,
        code_challenge=challenge,
        code_challenge_method="S256",
    )
    res = RedirectResponse(
        "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)
    )
    res.set_cookie(
        "oauth", state, max_age=300, secure=secure, httponly=True, samesite="lax"
    )
    return res


def first_google_login(c, db, user, claims):
    """Accept an approved invitation, never a password reset or an unregistered address."""
    email = user.email.strip().lower()
    domain = email.rsplit("@", 1)[-1]
    if (user.role == "super_admin" or user.get("google_link_blocked")
            or claims.get("email_verified") is not True
            or str(claims.get("email", "")).lower() != email
            or (domain != "gmail.com" and str(claims.get("hd", "")).lower() != domain)):
        return False
    return pending_invite(c, db, user)


def invite_key(db, user):
    # Bind the approval to this exact temporary credential and address.
    """Derive the audit key used to recognize an invitation for this account."""
    return sha(",".join((str(user[db.tenant]), str(user.id), user.email.strip().lower(),
                         user.role, user.password)))[:32]


def pending_invite(c, db, user):
    """Check explicit invitation tracking, falling back to completed reviews for older accounts."""
    if not user.must_change:
        return False
    if c.scalar(select(audit.c.id).where(
        audit.c.id == invite_key(db, user), audit.c.tenant == user[db.tenant],
        audit.c.event == "account.invited",
    )):
        return True
    # Compatibility with invitations issued before explicit tracking.
    query = (
        select(reviews.c.payload)
        .where(reviews.c.tenant == user[db.tenant], reviews.c.status == "completed")
        .order_by(reviews.c.expires.desc())
    )
    invited = corrected = resent = False
    version = 1
    for payload in c.scalars(query):
        review = decode(payload)
        steps = (
            review["input"].get("steps", [])
            if review["name"] == "plan.execute"
            else [{"operation": review["name"], "input": review["input"]}]
        )
        for step in reversed(steps):
            action = step["operation"]
            values = step["input"]
            if action == "employee.create" and user.role == "employee":
                invited |= str(values.get("values", {}).get("email", "")).lower() == user.email.lower()
            if action == "company.setup" and user.role == "owner":
                invited |= str(values.get("owner_email", "")).lower() == user.email.lower()
            if action == "account.reset" and values.get("id") == user.id:
                return False
            if action == "account.resend" and values.get("id") == user.id:
                resent = True
                version += 1
            if action == "account.update" and values.get("id") == user.id:
                version += 1
                changed = values.get("changes", {}).get("email")
                if isinstance(changed, str) and changed.strip().lower() == user.email.strip().lower():
                    corrected = True
            if (
                action == "invite." + user.role
                and isinstance(values.get("email"), str)
                and values["email"].strip().lower() == user.email.lower()
            ):
                invited = True
    return (invited or (corrected and resent)) and user[db.version] == version


@router.get("/api/auth/google/callback")
@obs.traced("oauth.callback")
def finish(req: Request, state: str, code: str = "", error: str = ""):
    """Validate the OAuth callback, resolve the account and redirect after authentication."""
    require(state and req.cookies.get("oauth") == state)
    db = req.app.state.db
    with db.engine.begin() as c:
        r = one(
            c,
            states.delete()
            .where(states.c.id == sha(state), states.c.expires > now())
            .returning(states),
        )
        require(r)
    if error == "access_denied":
        response = RedirectResponse("/", status_code=303)
        response.delete_cookie("oauth")
        return response
    require(code, "Missing authorization code.", 400)
    try:
        token = (
            httpx.post(
                "https://oauth2.googleapis.com/token",
                data=dict(
                    code=code,
                    client_id=client,
                    client_secret=secret,
                    redirect_uri=callback,
                    grant_type="authorization_code",
                    code_verifier=r.verifier,
                ),
                timeout=20,
            )
            .raise_for_status()
            .json()
        )
        g = verify_oauth2_token(token["id_token"], GoogleRequest(), client)
    except Exception:
        raise HTTPException(403, "Google verification failed.")
    require(g.get("nonce") == r.nonce and g.get("email_verified") is True)
    res = RedirectResponse("/", 303)
    res.delete_cookie("oauth")
    with db.engine.begin() as c:
        u = one(
            c,
            select(db.users).where(
                sa.func.lower(db.users.c.email) == g["email"].lower()
            ),
        )
        require(
            u and not u.disabled,
            "An invited, enabled account is required.",
        )
        if u.password == "!google-only!" and u.email.lower().endswith(
            "@bridgelabz.com"
        ):
            require(
                g.get("hd") == "bridgelabz.com",
                "Use your managed BridgeLabz Google account.",
            )
        require(not u.get("google_sub") or u.google_sub == g["sub"])
        if db.identities is not None:
            t = db.identities
            old = one(
                c,
                select(t).where(
                    t.c.provider == "google",
                    sa.or_(t.c.user_id == u.id, t.c.subject == g["sub"]),
                ),
            )
            require(not old or (old.user_id == u.id and old.subject == g["sub"]))
        link = one(c, select(links).where(links.c.id == u.id))
        if link:
            require(link.subject == g["sub"])
        else:
            c.execute(links.insert().values(id=u.id, subject=g["sub"]))
        if u.must_change:
            require(
                not u.get("temp_expires") or u.temp_expires > now(),
                "Invitation expired. Ask for a resend.",
            )
            require(
                first_google_login(c, db, u, g),
                "No eligible invitation for this Google account. Ask your administrator to check the invitation.",
            )
            changes = {
                "password": "!google-only!",
                "must_change": 0,
                db.version: u[db.version] + 1,
            }
            if "temp_expires" in db.users.c:
                changes["temp_expires"] = None
            activated = one(
                c,
                db.users.update()
                .where(
                    db.users.c.id == u.id,
                    db.users.c[db.version] == u[db.version],
                    db.users.c.password == u.password,
                    db.users.c.email == u.email,
                    db.users.c.disabled == u.disabled,
                    db.users.c.must_change == u.must_change,
                )
                .values(**changes)
                .returning(db.users),
            )
            require(activated, "Account changed. Sign in again.", 409)
            u = activated
            log(c, db.identity(u), "google.invitation_accepted", {})
        issue(c, db.identity(u), res)
    return res
