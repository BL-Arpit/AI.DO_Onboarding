"""Authorize account changes and deliver temporary credentials only after a reviewed commit."""

import telemetry as obs


from email.message import EmailMessage
from email.utils import parseaddr
import httpx
import smtplib, ssl
import os
import secrets
import sqlalchemy as sa
from sqlalchemy import select
from fastapi import HTTPException
import json
from database import jobs, now, one, require, rules, uid
import auth
from auth import ph, origin


def sender():
    return os.getenv("SMTP_FROM") or os.getenv("INVITE_FROM")


def mail_ready():
    return bool(
        sender()
        and (
            os.getenv("SMTP_HOST")
            or all(
                os.getenv(k)
                for k in (
                    "GMAIL_CLIENT_ID",
                    "GMAIL_CLIENT_SECRET",
                    "GMAIL_REFRESH_TOKEN",
                )
            )
        )
    )


def gmail_token():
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
    a, c, db = repo.a, repo.c, repo.db
    t = db.users
    cmd = step["command"].split(".")[1]
    fields = {}
    if cmd == "invite":
        bootstrap_hr = (initial_setup and a["role"] == "super_admin"
                        and step["role"] in {"hr_admin","hr_approver"} and "tenant" not in step)
        require(bootstrap_hr or step["role"] in rules["invites"].get(a["role"], []))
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
            "Configure SMTP_HOST and SMTP_FROM for invitations.",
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
                f"Sign in at {origin} with temporary password {temp}. Change it on first login.",
                None,
            )
        )
    if cmd == "invite":
        c.execute(t.insert().values(**fields))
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
    return {"id": key}


@obs.traced("mail.batch")
def deliver(db, batch):
    gmail = not os.getenv("SMTP_HOST")
    token = None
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
