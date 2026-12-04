"""Current identity reads, always from SQL; no vector or language-model authority."""

from fastapi import HTTPException

from app.repositories.database import connection
from app.security.policy import authorize_account

PUBLIC = ("id", "name", "email", "role", "tenant_id")


def read(actor, subject="self", target=""):
    with connection() as db:
        if subject == "self":
            rows = db.execute("SELECT * FROM users WHERE id=?", (actor["id"],)).fetchall()
        elif subject in {"owner", "hr_admin", "employee", "super_admin"}:
            rows = db.execute(
                "SELECT * FROM users WHERE tenant_id=? AND role=? ORDER BY name,id",
                (actor["tenant_id"], subject),
            ).fetchall()
        elif subject == "account" and target.strip():
            value = target.strip().casefold()
            rows = db.execute(
                "SELECT * FROM users WHERE tenant_id=? AND (id=? OR LOWER(email)=? OR LOWER(name)=?)",
                (actor["tenant_id"], target, value, value),
            ).fetchall()
            if len(rows) > 1:
                raise HTTPException(409, "More than one account matches. Use the work email.")
        else:
            raise HTTPException(422, "Choose self, owner, hr_admin, employee or an exact account.")
        result = []
        for row in rows:
            authorize_account(actor, row)
            result.append({k: row[k] for k in PUBLIC})
        company = db.execute(
            "SELECT name FROM tenants WHERE id=?", (actor["tenant_id"],)
        ).fetchone()
    return {"company": company["name"] if company else None, "accounts": result, "source": "sql"}


def reply(actor, subject="self", target=""):
    result = read(actor, subject, target)
    people = result["accounts"]
    if not people:
        return "No matching saved account was found.", None
    titles = {
        "super_admin": "super admin",
        "owner": "owner",
        "hr_admin": "HR admin",
        "employee": "employee",
    }
    return (
        "\n".join(
            f"{p['name']} — {titles[p['role']]} at {result['company']}; {p['email']}."
            for p in people
        ),
        None,
    )


def direct_question(text):
    """Small identity shortcuts remain available when the model is rate limited."""
    import re

    q = re.sub(r"[^a-z0-9 ]", "", text.casefold()).strip()
    if re.fullmatch(r"(?:is my name .+|what is my name now)", q):
        return "self"
    if q in {
        "who am i",
        "what is my name",
        "whats my name",
        "my name",
        "my identity",
        "my role",
        "who is logged in",
    }:
        return "self"
    if q in {
        "who is owner",
        "who is the owner",
        "what is the owner name",
        "what is owners name",
        "owner name",
        "who owns the company",
    }:
        return "owner"
    if q in {"what is the hr name", "who is hr", "who is the hr", "hr name"}:
        return "hr_admin"
    return None
