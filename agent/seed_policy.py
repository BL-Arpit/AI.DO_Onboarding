"""Preview or insert explicit baseline permissions for a tenant without policy rows."""

import argparse, json, os
from sqlalchemy import select
from aido.storage.database import Database, rules, one, uid
from aido.identity.policy import bindings


def baseline():
    """Derive baseline grants from the installed operation and read rules."""
    grants = set()
    for op, spec in rules["operations"].items():
        if op in bindings and op != "configuration.publish_document":
            for role in spec["roles"]:
                grants.add((role, *bindings[op], "tenant"))
    for name, spec in rules["entities"].items():
        resource, action = {
            "offers": ("action:offer.read", "execute"),
            "evidence": ("employees", "read"),
        }.get(name, (name, "read"))
        for role, scope in spec["read"].items():
            grants.add((role, resource, action, scope))
    for role in rules["account_reads"]:
        grants.add((role, "accounts", "read", "tenant"))
    return sorted(grants)


def seed(db, tenant):
    """Insert baseline permissions only for a known tenant that has no policy rows."""
    t = db.policy
    if t is None:
        raise RuntimeError("Missing host policy_rules table.")
    with db.engine.begin() as c:
        if not one(c, select(db.users.c.id).where(db.users.c[db.tenant] == tenant)):
            raise ValueError("Unknown tenant")
        if one(c, select(t.c.id).where(t.c.tenant_id == tenant)):
            raise ValueError("Tenant already has policy rules")
        c.execute(
            t.insert(),
            [
                dict(
                    tenant_id=tenant,
                    id=uid(),
                    role=role,
                    resource=res,
                    action=act,
                    spec=json.dumps({"scope": scope, "effect": "allow"}),
                )
                for role, res, act, scope in baseline()
            ],
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tenant")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.apply:
        seed(Database(os.environ["DATABASE_URL"]), args.tenant)
    else:
        print(json.dumps(baseline(), indent=2))
