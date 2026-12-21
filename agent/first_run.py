"""Validate one reviewed setup message and provision the current workspace atomically."""

import json
import re
from sqlalchemy import select, func, inspect, table, column
from database import ROOT, jobs, log, now, one, require, reviews, settings, sha, uid

TEMPLATE = (ROOT / "config/first-run.md").read_text(encoding="utf8")
FIELDS = {"Company name": "name", "Address": "address", "Signatory": "signatory"}
ROLES = {"Owner": "owner", "HR admin": "hr_admin"}


def marker(tenant):
    return sha("workspace-setup:" + tenant)[:32]


def complete(c, tenant):
    return bool(
        c.scalar(
            select(reviews.c.id).where(
                reviews.c.id == marker(tenant),
                reviews.c.tenant == tenant,
                reviews.c.status == "completed",
            )
        )
    )


def can_setup(c, db, a):
    if a["role"] == "super_admin":
        return True
    # A separately provisioned owner workspace may have no local super admin.
    u = db.users.c
    return a["role"] == "owner" and not c.scalar(
        select(u.id).where(u[db.tenant] == a["tenant"], u.role == "super_admin")
    )


def parse(text):
    require(isinstance(text, str) and len(text) <= 16000, "Invalid setup message.", 422)
    profile, people, seen = {}, [], set()
    instructions = set(TEMPLATE.splitlines())
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or (line in instructions and ":" not in line):
            continue
        label, _, value = line.partition(":")
        value = value.strip()
        require(
            label in FIELDS or label in ROLES, f"Check the label on line {number}.", 422
        )
        require(
            value and not re.search(r"[\[\]\x00-\x1f]", value),
            f"Fill in {label} on line {number}.",
            422,
        )
        if label in FIELDS:
            key = FIELDS[label]
            require(
                key not in profile and len(value) <= (500 if key == "address" else 120),
                f"Check {label} for duplicates or excessive length.",
                422,
            )
            profile[key] = value
            continue
        name, _, email = value.partition("|")
        name, email = name.strip(), email.strip().lower()
        require(
            0 < len(name) <= 120
            and len(email) <= 254
            and re.fullmatch(
                r"[a-z0-9_+%-]+(?:\.[a-z0-9_+%-]+)*@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",
                email,
            ),
            f"Use Full name | Email address on line {number}.",
            422,
        )
        require(email not in seen, f"Repeated email on line {number}.", 422)
        seen.add(email)
        people.append(dict(name=name, email=email, role=ROLES[label]))
    require(
        len(profile) == 3 and {p["role"] for p in people} == set(ROLES.values()),
        "Complete the company, at least one owner and at least one HR admin.",
        422,
    )
    require(len(people) <= 30, "Invite up to 30 people during setup.", 422)
    return profile, people


def create(db, c, a, text):
    from accounts import account
    from repository import Repository

    tenant = a["tenant"]
    require(can_setup(c, db, a), "Only the setup administrator can send this.", 403)
    require(not complete(c, tenant), "Setup already completed. Refresh the page.", 409)
    profile, people = parse(text)
    cfg, revision = db.company_config(c, tenant)
    cfg = {**cfg, "company": {**cfg["company"], **profile}}
    # Unique review ID prevents concurrent submissions from creating duplicate accounts.
    key = marker(tenant)
    c.execute(
        reviews.insert().values(
            id=key,
            tenant=tenant,
            actor=a["id"],
            revision=revision,
            status="pending",
            expires=now() + 900,
            payload="{}",
        )
    )
    repo = Repository(db, c, a)
    deliveries, steps, batch = [], [], []
    for person in people:
        existing = one(
            c, select(db.users).where(func.lower(db.users.c.email) == person["email"])
        )
        if existing:
            require(
                existing[db.tenant] == tenant
                and existing.role == person["role"]
                and not existing.disabled
                and existing.name.strip().casefold() == person["name"].casefold(),
                "An email conflicts with an existing account. Check the name and role.",
                409,
            )
            continue
        require(
            a["role"] == "super_admin" or person["role"] == "hr_admin",
            "An owner can only list existing owners and invite HR admins.",
            403,
        )
        account(
            repo,
            dict(command="account.invite", **person),
            deliveries,
            initial_setup=True,
        )
        steps.append(dict(operation="invite." + person["role"], input=person))
    values = dict(version=revision + 1, payload=json.dumps(cfg))
    if c.scalar(select(settings.c.id).where(settings.c.id == tenant)):
        require(
            c.execute(
                settings.update()
                .where(settings.c.id == tenant, settings.c.version == revision)
                .values(**values)
            ).rowcount
            == 1,
            "Company changed. Refresh and retry.",
            409,
        )
    else:
        c.execute(settings.insert().values(id=tenant, **values))
    # Preserve the tenant ID, policy data and foreign keys on legacy installations.
    if inspect(c).has_table("tenants"):
        tenants = table("tenants", column("id"), column("name"))
        c.execute(
            tenants.update().where(tenants.c.id == tenant).values(name=profile["name"])
        )
    for delivery in deliveries:
        job = uid()
        c.execute(
            jobs.insert().values(
                id=job,
                tenant=tenant,
                actor=a["id"],
                recipient=delivery[0],
                status="pending",
                created=now(),
                payload="{}",
            )
        )
        batch.append((job, delivery))
    c.execute(
        reviews.update()
        .where(reviews.c.id == key)
        .values(
            status="completed",
            payload=json.dumps(dict(name="plan.execute", input=dict(steps=steps))),
        )
    )
    log(c, a, "workspace.setup", {"invited": len(batch), "listed": len(people)})
    return batch
