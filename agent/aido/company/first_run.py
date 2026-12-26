"""Validate one reviewed setup message and provision the current workspace atomically."""

import json
import re
from sqlalchemy import select, func, inspect, table, column
from aido.storage.database import jobs, log, now, one, require, reviews, settings, sha, uid

from aido.company.company_setup import TEMPLATE, LABELS, ROLES, configure
from aido.company.company_tables import build


def marker(tenant):
    """Derive the stable review identifier for a tenant's initial setup."""
    return sha("workspace-setup:" + tenant)[:32]


def complete(c, tenant, *, preload=None):
    """Check the completed setup marker and optionally preload settings in the same query."""
    query = select(reviews.c.id).where(
        reviews.c.id == marker(tenant),
        reviews.c.tenant == tenant,
        reviews.c.status == "completed",
    )
    if preload is None:
        return bool(c.scalar(query))
    # Fetch optional local configuration alongside the same tenant setup check.
    row = one(c, query.outerjoin(settings, settings.c.id == reviews.c.tenant)
              .add_columns(settings.c.version, settings.c.payload))
    if row and row.version is not None:
        from aido.storage.database import decode
        preload[tenant] = (decode(row.payload), row.version)
    return bool(row)


def can_setup(c, db, a):
    """Allow bootstrap by a super admin or an owner in a tenant without a super admin."""
    if a["role"] == "super_admin":
        return True
    # A separately provisioned owner workspace may have no local super admin.
    u = db.users.c
    return a["role"] == "owner" and not c.scalar(
        select(u.id).where(u[db.tenant] == a["tenant"], u.role == "super_admin")
    )


def parse(text):
    """Parse the setup form, merge compatible HR roles and validate approval staffing."""
    require(isinstance(text, str) and len(text) <= 16000, "Invalid setup message.", 422)
    profile, people, seen = {}, [], {}
    instructions = {s.lstrip("# ") for s in TEMPLATE.splitlines() if ":" not in s}
    prose = " ".join(TEMPLATE.split())
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if (not line or line.lstrip("# ") in instructions or line.startswith("Testing note:")
                or (":" not in line and len(line)>30 and " ".join(line.split()) in prose)):
            continue
        label, _, value = line.partition(":")
        value = value.strip()
        if label in ("HR admin", "HR verifier") and value.lower() == "none":
            continue
        if label in ROLES and "|" not in value:
            value = " | ".join(value.rsplit(None, 1))
        require(label in LABELS, f"Check the label on line {number}.", 422)
        require(
            value
            and not re.search(r"[\x00-\x1f]", value)
            and not value.startswith("["),
            f"Fill in {label} on line {number}.",
            422,
        )
        if label == "Table":
            profile.setdefault(label, []).append(value)
            continue
        if label not in ROLES:
            require(
                label not in profile
                and len(value) <= (6000 if label.endswith("letter text") else 500),
                f"Check {label} for duplicates or excessive length.",
                422,
            )
            profile[label] = value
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
        if email in seen:
            other = seen[email]
            require(other["name"].casefold() == name.casefold() and
                    {other["role"], ROLES[label]} == {"hr_admin", "hr_approver"},
                    f"Conflicting or repeated account on line {number}.", 422)
            other["role"] = "hr_admin"
            continue
        seen[email] = dict(name=name, email=email, role=ROLES[label])
        people.append(seen[email])
    require(set(profile) == LABELS - set(ROLES) and any(p["role"] == "owner" for p in people),
            "Keep all settings and at least one owner.", 422)
    owner_hr = profile["Owners also manage HR"].lower() == "yes"
    require(owner_hr or any(p["role"] == "hr_admin" for p in people),
            "Step 2 needs an HR admin or owner-managed HR.", 422)
    if profile["Require a different person to approve"].lower() == "yes":
        require(sum(owner_hr or p["role"] != "owner" for p in people) >= 2,
                "Add a second reviewer in step 2 or turn off independent approval in step 5.", 422)
    require(len(people) <= 30, "Invite up to 30 people during setup.", 422)
    return profile, people


def prepare(db, c, a, text, expected=None):

    """Validate access, revision and invitees without writing settings or creating accounts."""
    tenant = a["tenant"]
    editing = complete(c, tenant)
    require(a["role"] in ("owner", "super_admin") if editing else can_setup(c, db, a))
    profile, people = parse(text)
    previous, revision = db.company_config(c, tenant)
    require(
        (expected == revision if editing else expected is None),
        "Setup changed. Refresh before approving.",
        409,
    )
    cfg = configure(previous, profile)
    from aido.storage.database import rules
    initial_hr = a["role"] == "super_admin" and (not editing or "employee_columns" not in previous)
    invites = []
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
            person["role"] in rules["invites"].get(a["role"], [])
            or (initial_hr and person["role"] in {"hr_admin", "hr_approver"}),
            "Use a super admin for new owners and an owner for later HR invitations.",
            403,
        )
        invites.append(person)
    return cfg, previous, revision, editing, invites, people


def create(db, c, a, text, expected=None):
    """Provision tables, settings and invitation jobs in one transaction and return pending deliveries."""
    from aido.identity.accounts import account
    from aido.storage.repository import Repository

    tenant = a["tenant"]
    cfg, previous, revision, editing, invites, people = prepare(db, c, a, text, expected)
    if editing:
        log(c, a, "config.snapshot", previous)
    key = uid() if editing else marker(tenant)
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
    for person in invites:
        account(
            repo,
            dict(command="account.invite", **person),
            deliveries,
            initial_setup=not editing or "employee_columns" not in previous,
        )
        steps.append(dict(operation="invite." + person["role"], input=person))
    # Serialize schema changes with the version check before adding any columns.
    if editing:
        current = c.scalar(
            select(settings.c.version).where(settings.c.id == tenant).with_for_update()
        )
        require(current == revision, "Settings changed. Reload and review again.", 409)
    build(c, tenant, cfg, db.employees is not None, previous)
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
            tenants.update()
            .where(tenants.c.id == tenant)
            .values(name=cfg["company"]["name"])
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
