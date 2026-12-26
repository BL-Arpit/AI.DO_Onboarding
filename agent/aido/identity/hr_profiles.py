"""Link HR accounts to employee drafts without changing verification or permissions."""

import sqlalchemy as sa
from aido.storage.database import decode, records, uid
from aido.storage.repository import Repository

HR = ("hr_admin", "hr_approver")


def ensure_profile(db, c, user, actor_id):
    """Link an unambiguous employee match or create an inactive HR draft."""
    tenant, key = user[db.tenant], user["id"]
    email = user["email"].strip().lower()
    t = db.employees
    if t is not None:
        matches = c.execute(sa.select(t).where(sa.or_(
            t.c.user_id == key, sa.func.lower(sa.func.trim(t.c.email)) == email
        ))).mappings().all()
        if matches:
            row = matches[0]
            if (len(matches) == 1 and row.tenant_id == tenant and row.user_id is None
                    and row.deleted_at is None):
                c.execute(t.update().where(t.c.id == row.id, t.c.tenant_id == tenant,
                    t.c.user_id.is_(None), t.c.deleted_at.is_(None), t.c.version == row.version
                ).values(user_id=key, version=t.c.version + 1))
            return
    else:
        for table, payload in ((records, "payload"), (db.prior_records, "data")):
            if table is None:
                continue
            rows = sa.select(table.c.owner, table.c[payload]).where(
                table.c.tenant == tenant, table.c.entity == "employees")
            for owner, data in c.execute(rows):
                if owner == key or str(decode(data).get("email")).strip().lower() == email:
                    return

    repo = Repository(db, c, {"id": actor_id, "tenant": tenant})
    repo.save(dict(entity="employees", id=uid(), owner=key, version=0,
                   name=user["name"], email=email, phone="", status="draft",
                   employment_status="inactive", last_maker=actor_id, verification={}))


def backfill(db, c):
    """Reconcile eligible HR accounts with their employee profiles at startup."""
    u = db.users.c
    query = sa.select(db.users).where(u.role.in_(HR), u.disabled == 0,
                                      u[db.tenant].is_not(None))
    if db.employees is not None:
        query = query.where(~sa.exists().where(db.employees.c.user_id == u.id))
    for user in c.execute(query.order_by(u.id).with_for_update()).mappings():
        ensure_profile(db, c, user, user.id)
