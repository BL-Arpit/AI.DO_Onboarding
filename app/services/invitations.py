"""Invitation tokens are bearer credentials: hash-only storage and one-time delivery."""

import base64
import hashlib
import hmac
import json
import secrets
import time
from email.message import EmailMessage
from html import escape
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.repositories.database import audit, connection
from app.security.policy import authorize_invitation

UNAVAILABLE = "Invitation unavailable. Ask your administrator."
NOTICE = "Only onboarded users can sign in, according to their assigned role. Contact your HR or administrator."


def hashed(value):
    return hashlib.sha256(value.encode()).hexdigest()


def actor(db):
    from app.core.context import actor_context

    value = actor_context.get()
    row = db.execute("SELECT * FROM users WHERE id=?", (value["id"],)).fetchone() if value else None
    if not row:
        raise HTTPException(403, "An authenticated inviter is required.")
    return dict(row)


def issue(db, inviter, user):
    authorize_invitation(inviter, user["role"], user["tenant_id"])
    if user["disabled"] or user["invitation_status"] != "invited":
        raise HTTPException(409, "Only pending invitations can be resent.")
    now = time.time()
    subject = hashed("target:" + user["email"].lower())
    for key, limit in [("inviter:" + inviter["id"], 20), (subject, 3)]:
        if (
            db.execute(
                "SELECT count(*) AS n FROM feature_invite_attempts WHERE subject=? AND created>?",
                (key, now - 3600),
            ).fetchone()["n"]
            >= limit
        ):
            raise HTTPException(429, "Invitation limit reached. Retry later.")
        db.execute("INSERT INTO feature_invite_attempts(subject,created) VALUES(?,?)", (key, now))
    db.execute(
        "UPDATE user_invitations SET used_at=? WHERE user_id=? AND used_at IS NULL",
        (now, user["id"]),
    )
    token = secrets.token_urlsafe(32)
    identifier = secrets.token_hex(16)
    db.execute(
        "INSERT INTO user_invitations(id,token_hash,user_id,tenant_id,role,invited_email,expires_at,used_at,created_by,created_at) VALUES(?,?,?,?,?,?,?,NULL,?,?)",
        (
            identifier,
            hashed(token),
            user["id"],
            user["tenant_id"],
            user["role"],
            user["email"],
            now + 72 * 3600,
            inviter["id"],
            now,
        ),
    )
    audit(db, None, inviter["id"], "invitation_created", user["role"])
    return Settings.load().app_url + "/login?" + urlencode({"invite": token})


def deliver(invited):
    results = []
    for eid, email, _ in invited:
        from app.core.context import pending_invite_links

        staged = pending_invite_links.get() or {}
        with connection() as db:
            db.execute("BEGIN IMMEDIATE")
            inviter = actor(db)
            user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            if not user:
                raise HTTPException(404, "Account unavailable.")
            prepared = staged.pop(user["id"], None)
            if prepared:
                link, company, inviter_name, role = prepared
            else:
                link = issue(db, inviter, dict(user))
                company = db.execute(
                    "SELECT name FROM tenants WHERE id=?", (user["tenant_id"],)
                ).fetchone()["name"]
                inviter_name, role = inviter["name"], user["role"]
        accepted = send_link(email, company, inviter_name, role, link)
        value = {"id": eid, "email": email, "email_accepted": accepted}
        if not accepted:
            value["invite_link"] = link
        results.append(value)
    return results


def send_link(email, company, inviter, role, link):
    from app.services.mail import gmail_credentials

    try:
        token, sender = gmail_credentials()
    except HTTPException:
        return False
    message = EmailMessage()
    message["From"] = sender
    message["To"] = email
    message["Subject"] = "Your company onboarding invitation"
    message.set_content(
        f"{inviter} invited you to {company} as {role}.\nSign in: {link}\nThis invitation expires in 72 hours."
    )
    message.add_alternative(
        f'<p>{escape(inviter)} invited you to {escape(company)} as {escape(role)}.</p><p><a href="{escape(link, quote=True)}">Accept invitation</a></p><p>Expires in 72 hours.</p>',
        subtype="html",
    )
    try:
        r = httpx.post(
            "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
            headers={"Authorization": "Bearer " + token},
            json={"raw": base64.urlsafe_b64encode(message.as_bytes()).decode()},
            timeout=8,
        )
        return r.is_success
    except httpx.RequestError:
        return False


def valid_invitation(db, identifier):
    row = db.execute("SELECT * FROM user_invitations WHERE id=?", (identifier,)).fetchone()
    if not row or row["used_at"] is not None or row["expires_at"] <= time.time():
        raise HTTPException(401, UNAVAILABLE)
    user = db.execute("SELECT * FROM users WHERE id=?", (row["user_id"],)).fetchone()
    if (
        not user
        or user["disabled"]
        or user["email"].lower() != row["invited_email"].lower()
        or user["tenant_id"] != row["tenant_id"]
        or user["role"] != row["role"]
    ):
        raise HTTPException(401, UNAVAILABLE)
    return row, user


def claim(db, token):
    if len(token) != 43:
        raise HTTPException(401, UNAVAILABLE)
    row = db.execute(
        "SELECT id FROM user_invitations WHERE token_hash=?", (hashed(token),)
    ).fetchone()
    if not row:
        raise HTTPException(401, UNAVAILABLE)
    invitation, user = valid_invitation(db, row["id"])
    raw = secrets.token_urlsafe(32)
    db.execute(
        "INSERT INTO invitation_claims(claim_hash,invitation_id,expires) VALUES(?,?,?)",
        (hashed(raw), row["id"], time.time() + 900),
    )
    name = db.execute("SELECT name FROM tenants WHERE id=?", (user["tenant_id"],)).fetchone()[
        "name"
    ]
    audit(db, None, None, "invitation_opened")
    return raw, {"company": name, "role": invitation["role"]}


def claimed(db, raw):
    row = db.execute(
        "SELECT invitation_id,expires FROM invitation_claims WHERE claim_hash=?", (hashed(raw),)
    ).fetchone()
    if not row or row["expires"] <= time.time():
        raise HTTPException(401, UNAVAILABLE)
    return valid_invitation(db, row["invitation_id"])


def consume(db, invitation, user):
    # Caller holds the transaction-wide lock, so replay and concurrent consumes serialize.
    valid_invitation(db, invitation["id"])
    db.execute(
        "UPDATE user_invitations SET used_at=? WHERE id=? AND used_at IS NULL",
        (time.time(), invitation["id"]),
    )
    db.execute(
        "UPDATE users SET invitation_status='onboarded',must_change=0,temp_expires=NULL,account_version=account_version+1 WHERE id=?",
        (user["id"],),
    )
    db.execute("DELETE FROM invitation_claims WHERE invitation_id=?", (invitation["id"],))
    audit(db, None, user["id"], "invitation_accepted")


def login_policy(db, user):
    if user["role"] == "super_admin":
        return {"allow_password": True, "allow_google": True}
    row = db.execute(
        "SELECT configuration FROM company_config_md_versions WHERE tenant_id=? ORDER BY version DESC LIMIT 1",
        (user["tenant_id"],),
    ).fetchone()
    return (json.loads(row["configuration"]).get("login_policy") if row else None) or {
        "allow_password": True,
        "allow_google": True,
    }


def throttle(email, ip):
    settings = Settings.load()
    now = time.time()
    keys = [
        hmac.new(settings.secret.encode(), v.encode(), hashlib.sha256).hexdigest()
        for v in ("ip:" + ip, "email:" + email.strip().lower())
    ]
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM auth_attempts WHERE created<?", (now - 60,))
        for key in keys:
            if (
                db.execute(
                    "SELECT count(*) AS attempts FROM auth_attempts WHERE subject=?", (key,)
                ).fetchone()["attempts"]
                >= 10
            ):
                raise HTTPException(
                    429,
                    "Too many login attempts. Retry in a minute.",
                    headers={"Retry-After": "60"},
                )
        for key in keys:
            db.execute("INSERT INTO auth_attempts VALUES(?,?)", (key, now))


def session(db, user, response):
    from app.core.auth import csrf_for, digest, set_session

    raw = secrets.token_urlsafe(32)
    now = time.time()
    db.execute(
        "INSERT INTO auth_sessions VALUES(?,?,?,?)",
        (digest(raw), user["id"], now + Settings.load().session_seconds, now),
    )
    set_session(response, raw)
    return {"csrf_token": csrf_for(raw)}
