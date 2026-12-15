"""Credential-free outbox payloads; credentials exist only in env or delivery memory."""

import base64
import os
import secrets
import time
from email.message import EmailMessage

import httpx
from fastapi import HTTPException

from app.core.auth import hasher
from app.core.config import Settings
from app.engine.jobs import HANDLERS
from app.engine.policy import authorize
from app.engine.storage import audit
from app.repositories.database import connection


def gmail(message):
    credentials = {
        key: os.getenv("GMAIL_" + key.upper(), "")
        for key in ("client_id", "client_secret", "refresh_token")
    }
    sender = os.getenv("INVITE_FROM", "")
    if not sender or not all(credentials.values()):
        raise ValueError("Mail not configured")
    with httpx.Client(timeout=8) as client:
        token = client.post(
            "https://oauth2.googleapis.com/token",
            data={**credentials, "grant_type": "refresh_token"},
        )
        token.raise_for_status()
        message["From"] = sender
        sent = client.post(
            "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
            headers={"Authorization": "Bearer " + token.json()["access_token"]},
            json={"raw": base64.urlsafe_b64encode(message.as_bytes()).decode()},
        )
        sent.raise_for_status()
    return {"status": "gmail_accepted"}


def invitation(tenant, payload, idem):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        user = db.execute(
            "SELECT * FROM users WHERE tenant_id=? AND id=?", (tenant, payload["user_id"])
        ).fetchone()
        inviter = db.execute(
            "SELECT * FROM users WHERE tenant_id=? AND id=?", (tenant, payload["inviter"])
        ).fetchone()
        if not user or user["disabled"] or not inviter or inviter["disabled"]:
            raise HTTPException(409, "Invitation account unavailable.")
        from app.core.features import enabled

        pending_link = enabled("FEATURE_GOOGLE_LOGIN") and user["invitation_status"] == "invited"
        if not user["must_change"] and not pending_link:
            return {"status": "already_activated", "idempotency_key": idem}
        authorize(db, dict(inviter), "action:invite." + user["role"], "execute")
        message = EmailMessage()
        message["To"] = user["email"]
        message["Subject"] = "Your company onboarding invitation"
        if enabled("FEATURE_GOOGLE_LOGIN"):
            from app.services.invitations import issue

            link = issue(db, dict(inviter), dict(user))
            message.set_content("Accept your invitation: " + link)
        else:
            password = secrets.token_urlsafe(24)
            db.execute(
                "UPDATE users SET password=?,must_change=1,temp_expires=? WHERE tenant_id=? AND id=?",
                (hasher.hash(password), time.time() + 86400, tenant, user["id"]),
            )
            message.set_content(
                "Sign in at "
                + Settings.load().app_url
                + "\nEmail: "
                + user["email"]
                + "\nTemporary password: "
                + password
                + "\nChange your password at first sign-in."
            )
        audit(
            db,
            {"tenant_id": tenant, "id": inviter["id"]},
            "invitation.prepared",
            user["id"],
            {"job": idem},
        )
    return gmail(message)


def install():
    HANDLERS["invitation"] = invitation


def prepare_user(db, identifier):
    from app.core.features import enabled

    if enabled("FEATURE_GOOGLE_LOGIN"):
        db.execute(
            "UPDATE users SET invitation_status='invited',password_set=0,must_change=0,temp_expires=NULL WHERE id=?",
            (identifier,),
        )
