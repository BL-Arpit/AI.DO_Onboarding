"""Authorize account changes and deliver temporary credentials only after a reviewed commit."""

from aido.observability import telemetry as obs


from email.message import EmailMessage
from email.utils import parseaddr
import httpx
import smtplib, ssl
import os
import base64
import secrets
import sqlalchemy as sa
from sqlalchemy import select
from fastapi import HTTPException
import json
from aido.storage.database import audit, jobs, now, one, require, rules, uid
from aido.identity import auth
from aido.identity.auth import ph, origin


def gmail_api():
    """Select the Gmail REST transport only when explicitly configured."""
    return os.getenv("MAIL_TRANSPORT", "smtp").strip().lower() == "gmail_api"


def sender():
    """Resolve the outgoing address for the selected mail transport."""
    if gmail_api() and os.getenv("GMAIL_USER"):
        return os.environ["GMAIL_USER"]
    return os.getenv("SMTP_FROM") or os.getenv("INVITE_FROM")


def mail_ready():
    """Check sender and transport settings without contacting the mail server."""
    oauth = all(os.getenv(k) for k in (
        "GMAIL_CLIENT_ID", "GMAIL_CLIENT_SECRET", "GMAIL_REFRESH_TOKEN"
    ))
    return bool(sender() and (oauth or (not gmail_api() and os.getenv("SMTP_HOST"))))


def mail_failure(exc):
    # Keep provider bodies, addresses, credentials and OAuth tokens out of logs.
    """Convert provider errors to log-safe codes without exposing response bodies."""
    if isinstance(exc, httpx.HTTPStatusError):
        try:
            error = exc.response.json()["error"]
            if isinstance(error, str) and error in ("invalid_grant", "invalid_client", "unauthorized_client"):
                return error
            for detail in error.get("details", []):
                if detail.get("reason") in ("ACCESS_TOKEN_SCOPE_INSUFFICIENT", "SERVICE_DISABLED"):
                    return detail["reason"]
        except (ValueError, AttributeError, KeyError, TypeError):
            pass
        return f"gmail_http_{exc.response.status_code}"
    return type(exc).__name__


def gmail_token():
    """Exchange the configured refresh token for a short-lived Gmail access token."""
    reply = httpx.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": os.environ["GMAIL_CLIENT_ID"],
            "client_secret": os.environ["GMAIL_CLIENT_SECRET"],
            "refresh_token": os.environ["GMAIL_REFRESH_TOKEN"],
            "grant_type": "refresh_token",
        },
        timeout=15,
    )
    reply.raise_for_status()
    return reply.json()["access_token"]


@obs.traced("account.change")
def account(repo, step, deliveries, *, initial_setup=False):
    """Apply an authorized account change and collect invitations for delivery after commit."""
    a, c, db = repo.a, repo.c, repo.db
    t = db.users
    cmd = step["command"].split(".")[1]
    fields = {}
    if cmd == "invite":
        bootstrap_hr = (initial_setup and a["role"] == "super_admin"
                        and step["role"] in {"hr_admin","hr_approver"} and "tenant" not in step)
        owner_employee = (a["role"] == "owner" and step["role"] == "employee"
                          and "tenant" not in step and repo.cfg["access"].get("owner_hr"))
        require(bootstrap_hr or owner_employee or step["role"] in rules["invites"].get(a["role"], []))
        key = uid()
        fields = {
            "id": key,
            db.tenant: step.get("tenant", a["tenant"]),
            "name": step["name"],
            "email": step["email"].strip().lower(),
            "role": step["role"],
            db.version: 1,
            "disabled": 0,
        }
        require(
            not one(c, select(t).where(sa.func.lower(t.c.email) == fields["email"])),
            "Account already exists.",
            409,
        )
    else:
        key = step["id"]
        u = one(c, select(t).where(t.c.id == key, t.c[db.tenant] == a["tenant"]))
        require(
            u
            and (
                (
                    cmd == "update"
                    and key == a["id"]
                    and a["role"] == "employee"
                    and step.get("changes", {}).get("email", u.email) == u.email
                )
                or (
                    cmd == "assign_tenant"
                    and key == a["id"]
                    and a["role"] == "super_admin"
                )
                or u.role in rules["invites"].get(a["role"], [])
            )
        )
        fields[db.version] = u[db.version] + 1
        if cmd == "update":
            fields.update(
                {k: v for k, v in step["changes"].items() if k in ("name", "email")}
            )
        elif cmd == "assign_tenant":
            fields[db.tenant] = step["tenant"]
        elif cmd in ("disable", "enable", "status"):
            fields["disabled"] = int(step.get("disabled", cmd == "disable"))
        elif cmd not in ("reset", "resend"):
            raise HTTPException(422, "Unknown account command.")
    invited = (cmd == "invite" and not step.get("google_only")) or (
        cmd in ("resend", "update") and auth.pending_invite(c, db, u)
    )
    if cmd == "invite" and step.get("google_only"):
        require(
            auth.google and auth.secure,
            "Configure Google login and the HTTPS app URL first.",
            503,
        )
        require(mail_ready(), "Configure SMTP first.", 503)
        fields.update(password="!google-only!", must_change=0)
        deliveries.append(
            (
                fields["email"],
                "Welcome to AI.DO",
                f"Hello {fields['name']},\n\nSign in to AI.DO with your BridgeLabz Google account:\n"
                f"{auth.origin}/api/auth/google/start\n\nNo separate AI.DO password is required.",
                None,
            )
        )
    elif cmd in ("invite", "reset", "resend"):
        require(
            mail_ready(),
            "Configure the email sender and SMTP or Gmail API credentials.",
            503,
        )
        if cmd == "resend":
            require(u.must_change, "Account already activated.", 409)
        temp = secrets.token_urlsafe(18)
        fields.update(password=ph.hash(temp), must_change=1)
        if "temp_expires" in t.c:
            fields["temp_expires"] = now() + 86400
        deliveries.append(
            (
                fields.get("email") or u.email,
                "Workspace invitation",
                (f"Sign in directly with your invited Google account: {origin}/api/auth/google/start"
                 "\nNo password change is needed with Google.\n\n" if invited and auth.google else "")
                + f"For password sign-in at {origin}, use {temp} and change it on first login.",
                None,
            )
        )
    if cmd == "invite":
        c.execute(t.insert().values(**fields))
        from aido.identity.hr_profiles import HR, ensure_profile
        if fields["role"] in HR:
            ensure_profile(db, c, fields, a["id"])
    else:
        require(
            c.execute(
                t.update()
                .where(t.c.id == key, t.c[db.version] == u[db.version])
                .values(**fields)
            ).rowcount
            == 1,
            "Account changed.",
            409,
        )
    if invited:
        current = one(c, select(t).where(t.c.id == key))
        ref = auth.invite_key(db, current)
        if not c.scalar(select(audit.c.id).where(audit.c.id == ref)):
            c.execute(audit.insert().values(
                id=ref, tenant=current[db.tenant], actor=a["id"],
                event="account.invited", created=now(), payload="{}",
            ))
    return {"id": key}


@obs.traced("mail.batch")
def deliver(db, batch):
    """Send committed mail jobs and record each outcome without blindly retrying uncertain sends."""
    gmail = not os.getenv("SMTP_HOST")
    token = None
    failed = 0
    for key, (email, subject, text, attachment) in batch:
        with obs.span("mail.send") as delivery_span:
            failure = {}
            status = "delivery_unknown"
            try:
                msg = EmailMessage()
                msg["To"] = email
                msg["From"] = sender()
                msg["Subject"] = subject
                msg.set_content(text)
                if attachment:
                    msg.add_attachment(
                        attachment,
                        maintype="application",
                        subtype="vnd.openxmlformats-officedocument.wordprocessingml.document",
                        filename="offer.docx",
                    )
                if gmail_api():
                    token = token or gmail_token()
                    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
                    result = httpx.post(
                        "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                        headers={"Authorization": "Bearer " + token},
                        json={"raw": raw}, timeout=20,
                    )
                    result.raise_for_status()
                    if not result.json().get("id"):
                        raise ValueError("No Gmail message ID")
                else:
                    port = int(os.getenv("SMTP_PORT", "587"))
                    factory = smtplib.SMTP_SSL if port == 465 else smtplib.SMTP
                    with factory(
                        os.getenv("SMTP_HOST") or "smtp.gmail.com", port, timeout=20
                    ) as smtp:
                        if port != 465:
                            smtp.starttls(context=ssl.create_default_context())
                        if gmail:
                            token = token or gmail_token()
                            address = os.getenv("GMAIL_USER") or parseaddr(sender())[1]
                            auth_string = f"user={address}\x01auth=Bearer {token}\x01\x01"
                            smtp.auth(
                                "XOAUTH2",
                                lambda challenge=None: (
                                    auth_string if challenge is None else ""
                                ),
                            )
                        elif os.getenv("SMTP_USER"):
                            smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
                        smtp.send_message(msg)
                status = "sent"
            except Exception as exc:
                failure = {"error_type": type(exc).__name__}
                failed += 1
                if isinstance(exc, httpx.HTTPStatusError):
                    failure["provider_code"] = mail_failure(exc)
                    failure["provider_http_status"] = exc.response.status_code
                    failure["reason"] = ("gmail_token" if exc.request.url.host == "oauth2.googleapis.com"
                                         else "gmail_send")
                elif isinstance(exc, OSError):
                    failure["reason"] = "mail_os_error_" + str(exc.errno)
                delivery_span.update(failure)
            with db.engine.begin() as c:
                c.execute(
                    jobs.update()
                    .where(jobs.c.id == key)
                    .values(status=status, payload=json.dumps(failure))
                )
            delivery_span.update(
                delivery=status, outcome="ok" if status == "sent" else "error"
            )
    if failed:
        obs.annotate(outcome="error", reason="mail_delivery_unknown", failed=failed)
