"""Google OIDC code + PKCE. Roles come exclusively from existing database users."""

import base64
import hashlib
import hmac
import os
import secrets
import time
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException
from google.oauth2 import id_token

from app.core.config import Settings
from app.repositories.database import audit, connection
from app.services import invitations as invites

AUTHORIZATION = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
JWKS = "https://www.googleapis.com/oauth2/v3/certs"


def configuration():
    settings = Settings.load()
    client = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    secret = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    redirect = os.getenv("GOOGLE_REDIRECT_URI", "").strip()
    if (
        not client
        or not secret
        or not settings.app_url.startswith("https://")
        or redirect != settings.app_url + "/api/auth/google/callback"
    ):
        raise HTTPException(
            503, "Configure Google OAuth with an HTTPS APP_URL and its exact callback URI."
        )
    return client, secret, redirect


def signature(raw):
    return hmac.new(
        Settings.load().secret.encode(), ("oauth:" + raw).encode(), hashlib.sha256
    ).hexdigest()


def start(claim_cookie=None, link_user=None, link_session=None, ip="unknown"):
    client, _, redirect = configuration()
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        # Separate pre-authentication IP limiter bounds authorization-state creation.
        key = invites.hashed("oauth-start:" + ip)
        now = time.time()
        if (
            db.execute(
                "SELECT count(*) AS n FROM feature_invite_attempts WHERE subject=? AND created>?",
                (key, now - 60),
            ).fetchone()["n"]
            >= 10
        ):
            raise HTTPException(429, "Retry Google sign-in in a minute.")
        db.execute("INSERT INTO feature_invite_attempts(subject,created) VALUES(?,?)", (key, now))
        if claim_cookie:
            invites.claimed(db, claim_cookie)
        db.execute(
            "INSERT INTO oauth_login_states(state_hash,nonce,verifier,claim_hash,link_user,link_session,expires,used) VALUES(?,?,?,?,?,?,?,0)",
            (
                invites.hashed(state),
                nonce,
                verifier,
                invites.hashed(claim_cookie) if claim_cookie else None,
                link_user,
                link_session,
                now + 600,
            ),
        )
        audit(db, None, link_user, "google_login_started")
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    )
    return AUTHORIZATION + "?" + urlencode(
        {
            "client_id": client,
            "redirect_uri": redirect,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
    ), state + "." + signature(state)


def verify_token(raw, nonce):
    client, _, _ = configuration()
    if not isinstance(raw, str) or len(raw) > 16384:
        raise HTTPException(401, "Google sign-in unavailable.")

    def cert_request(url, method="GET", **kwargs):
        if url != JWKS:
            raise ValueError("Unexpected key endpoint.")
        response = httpx.get(JWKS, timeout=10, follow_redirects=False)
        if len(response.content) > 1024 * 1024:
            raise ValueError("Key response too large.")
        return type(
            "CertificateResponse", (), {"status": response.status_code, "data": response.content}
        )()

    try:
        info = id_token.verify_token(raw, cert_request, audience=client, certs_url=JWKS)
        if not {"sub", "iss", "exp", "iat", "email", "email_verified", "nonce"} <= set(info):
            raise ValueError()
        if (
            info["iss"] not in ("accounts.google.com", "https://accounts.google.com")
            or info["email_verified"] is not True
            or info["nonce"] != nonce
            or info.get("azp", client) != client
        ):
            raise ValueError()
        if (
            not isinstance(info["sub"], str)
            or not 1 <= len(info["sub"]) <= 255
            or info["exp"] <= time.time()
            or info["iat"] > time.time() + 30
        ):
            raise ValueError()
        from app.schemas.employee import EmployeeInput

        info["email"] = EmployeeInput.email_clean(info["email"])
        return info
    except Exception:
        # Never echo the token, upstream diagnostics, email or unverified claims.
        raise HTTPException(401, "Google sign-in unavailable.") from None


def authenticate(
    info, response, claim_cookie=None, link_user=None, link_session=None, request_session=None
):
    from app.services.employment import check_login

    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        invitation = None
        if claim_cookie:
            invitation, user = invites.claimed(db, claim_cookie)
            if user["email"].lower() != info["email"].lower():
                raise HTTPException(403, "Use the Google account matching your invitation.")
        else:
            identity = db.execute(
                "SELECT user_id FROM user_identities WHERE provider='google' AND subject=?",
                (info["sub"],),
            ).fetchone()
            user = (
                db.execute("SELECT * FROM users WHERE id=?", (identity["user_id"],)).fetchone()
                if identity
                else db.execute(
                    "SELECT * FROM users WHERE lower(email)=?", (info["email"].lower(),)
                ).fetchone()
            )
        if (
            not user
            or user["disabled"]
            or user["role"] not in ("super_admin", "owner", "hr_admin", "employee")
        ):
            raise HTTPException(403, invites.NOTICE)
        if (
            user["role"] == "super_admin"
            and info["email"].lower() != os.getenv("SUPER_ADMIN_EMAIL", "").strip().lower()
        ):
            raise HTTPException(403, invites.NOTICE)
        if user["invitation_status"] == "invited" and not invitation:
            raise HTTPException(403, invites.NOTICE)
        if not invites.login_policy(db, user)["allow_google"]:
            raise HTTPException(403, "Google sign-in is disabled for this company.")
        check_login(user)
        existing = db.execute(
            "SELECT * FROM user_identities WHERE provider='google' AND (user_id=? OR subject=?)",
            (user["id"], info["sub"]),
        ).fetchall()
        if any(r["user_id"] != user["id"] or r["subject"] != info["sub"] for r in existing):
            raise HTTPException(403, "Google identity does not match this account.")
        if link_user:
            session = db.execute(
                "SELECT * FROM auth_sessions WHERE token_hash=? AND user_id=?",
                (link_session, link_user),
            ).fetchone()
            if (
                user["id"] != link_user
                or info["email"].lower() != user["email"].lower()
                or request_session != link_session
                or not session
                or session["expires"] <= time.time()
                or session["last_seen"] + Settings.load().idle_seconds <= time.time()
            ):
                raise HTTPException(403, "Link request unavailable.")
        elif user["google_link_blocked"] and not existing:
            raise HTTPException(403, "Sign in with your password to link Google again.")
        if not existing:
            db.execute(
                "INSERT INTO user_identities(user_id,provider,subject,email,linked_at) VALUES(?,'google',?,?,?)",
                (user["id"], info["sub"], info["email"], time.time()),
            )
            db.execute("UPDATE users SET google_link_blocked=0 WHERE id=?", (user["id"],))
            audit(db, None, user["id"], "google_identity_linked")
        if invitation:
            invites.consume(db, invitation, user)
        audit(db, None, user["id"], "login_succeeded", "google")
        return invites.session(db, user, response)


def callback(code, state, cookie, response, claim_cookie=None, request_session=None, ip="unknown"):
    if (
        not state
        or len(state) > 128
        or not cookie
        or not hmac.compare_digest(cookie, state + "." + signature(state))
        or not code
        or len(code) > 4096
    ):
        raise HTTPException(401, "Google state unavailable.")
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT * FROM oauth_login_states WHERE state_hash=?", (invites.hashed(state),)
        ).fetchone()
        if not row or row["used"] or row["expires"] <= time.time():
            raise HTTPException(401, "Google state unavailable.")
        if row["claim_hash"] != (invites.hashed(claim_cookie) if claim_cookie else None):
            raise HTTPException(401, "Google state unavailable.")
        db.execute(
            "UPDATE oauth_login_states SET used=1 WHERE state_hash=?", (invites.hashed(state),)
        )
    client, secret, redirect = configuration()
    try:
        result = httpx.post(
            TOKEN,
            data={
                "code": code,
                "client_id": client,
                "client_secret": secret,
                "redirect_uri": redirect,
                "grant_type": "authorization_code",
                "code_verifier": row["verifier"],
            },
            timeout=10,
            follow_redirects=False,
        )
        result.raise_for_status()
        info = verify_token(result.json().get("id_token"), row["nonce"])
    except HTTPException:
        raise
    except (httpx.RequestError, httpx.HTTPStatusError, ValueError, TypeError, AttributeError):
        raise HTTPException(401, "Google sign-in unavailable.") from None
    invites.throttle(info["email"], ip)
    try:
        return authenticate(
            info, response, claim_cookie, row["link_user"], row["link_session"], request_session
        )
    except HTTPException:
        with connection() as db:
            audit(db, None, None, "login_denied", "google")
        raise
