"""Read and write scoped records with optimistic versions and existing employee column mappings."""

import telemetry as obs


import json
from sqlalchemy import select
from database import decode, files, now, one, records, require, rules, scoped
from policy import grant


class Repository:
    def __init__(self, db, c, a):
        self.db, self.c, self.a = db, c, a
        self.tenant = a["tenant"]
        self.cfg, self.revision = db.company_config(c, self.tenant)

    @obs.traced("record.query")
    def query(self, entity, where=None, archived=False, limit=100):
        spec = rules["entities"].get(entity, {})
        scope = spec.get("read", {}).get(self.a["role"])
        require(scope in ("tenant", "self"))
        require(not archived or self.a["role"] in ("hr_admin", "owner", "super_admin"))
        native = entity == "employees" and self.db.employees is not None
        t = self.db.employees if native else records
        q = (
            select(t).where(t.c.tenant_id == self.tenant)
            if native
            else select(t).where(t.c.tenant == self.tenant, t.c.entity == entity)
        )
        if not archived:
            q = q.where(t.c.deleted_at.is_(None) if native else t.c.archived == 0)
        if scope == "self":
            q = q.where((t.c.user_id if native else t.c.owner) == self.a["id"])
        if where and "id" in where:
            q = q.where(t.c.id == where["id"])
        resource, action = {
            "offers": ("action:offer.read", "execute"),
            "evidence": ("employees", "read"),
        }.get(entity, (entity, "read"))
        out = []
        for r in self.c.execute(q.order_by(t.c.id)).mappings():
            if native:
                item = {
                    **decode(r.fields),
                    **{
                        k: r[k]
                        for k in [
                            "id",
                            "name",
                            "email",
                            "phone",
                            "version",
                            "status",
                            "employment_status",
                            "status_reason",
                        ]
                        if k in r
                    },
                    "entity": entity,
                    "verification": decode(r.verification),
                    "owner": r.user_id,
                    "archived": r.deleted_at is not None,
                }
            else:
                item = {
                    **decode(r.payload),
                    "entity": entity,
                    "id": r.id,
                    "owner": r.owner,
                    "version": r.version,
                    "archived": bool(r.archived),
                }
            if not grant(self.db, self.c, self.a, resource, action, item["owner"]):
                continue
            if all(item.get(k) == v for k, v in (where or {}).items()):
                out.append(item)
            if len(out) >= limit:
                break
        if not native and self.db.prior_records is not None and len(out) < limit:
            old = self.db.prior_records
            prior = select(old).where(
                old.c.tenant == self.tenant,
                old.c.entity == entity,
                ~old.c.id.in_(select(records.c.id)),
            )
            if scope == "self":
                prior = prior.where(old.c.owner == self.a["id"])
            if not archived:
                prior = prior.where(old.c.archived == 0)
            if where and "id" in where:
                prior = prior.where(old.c.id == where["id"])
            for row in self.c.execute(prior).mappings():
                if not grant(self.db, self.c, self.a, resource, action, row.owner):
                    continue
                item = {
                    **decode(row.data),
                    "entity": entity,
                    "owner": row.owner,
                    "id": row.id,
                    "version": row.version,
                    "archived": bool(row.archived),
                }
                if all(item.get(k) == v for k, v in (where or {}).items()):
                    out.append(item)
                if len(out) >= limit:
                    break
        return out

    def get(self, entity, key, archived=False):
        found = self.query(entity, {"id": key}, archived, 1)
        require(found, "Record unavailable.", 404)
        return found[0]

    @obs.traced("record.save")
    def save(self, r):
        native = r["entity"] == "employees" and self.db.employees is not None
        t = self.db.employees if native else records
        version = r["version"]
        data = {
            k: v
            for k, v in r.items()
            if k not in ("entity", "owner", "id", "version", "archived")
        }
        if native:
            direct = {
                k: data.pop(k)
                for k in (
                    "name",
                    "email",
                    "phone",
                    "status",
                    "employment_status",
                    "status_reason",
                )
                if k in data and k in t.c
            }
            values = dict(
                **direct,
                fields=json.dumps(data),
                verification=json.dumps(data.get("verification", {})),
                deleted_at=now() if r.get("archived") else None
            )
            if not version:
                values.update(
                    tenant_id=self.tenant,
                    user_id=r["owner"],
                    created_by=self.a["id"],
                    client=data.get("client", ""),
                    track=data.get("track", ""),
                )
        else:
            values = dict(
                tenant=self.tenant,
                entity=r["entity"],
                owner=r["owner"],
                archived=int(bool(r.get("archived"))),
                payload=json.dumps(data),
            )
        values["version"] = version + 1
        if (
            version
            and not native
            and self.db.prior_records is not None
            and not one(self.c, select(t.c.id).where(t.c.id == r["id"]))
        ):
            old = self.db.prior_records
            require(
                one(
                    self.c,
                    select(old.c.id).where(
                        old.c.tenant == self.tenant,
                        old.c.id == r["id"],
                        old.c.entity == r["entity"],
                        old.c.version == version,
                    ),
                ),
                "Legacy record changed.",
                409,
            )
            self.c.execute(t.insert().values(id=r["id"], **values))
        elif version:
            tenant_col = t.c.tenant_id if native else t.c.tenant
            require(
                self.c.execute(
                    t.update()
                    .where(
                        t.c.id == r["id"],
                        tenant_col == self.tenant,
                        t.c.version == version,
                    )
                    .values(**values)
                ).rowcount
                == 1,
                "Stale record.",
                409,
            )
        else:
            self.c.execute(t.insert().values(id=r["id"], **values))
        r["version"] += 1
        return r

    @obs.traced("document.read")
    def blob(self, key):
        obs.annotate(file_ref=obs.file_ref(key))
        r = one(self.c, select(files).where(files.c.id == key, scoped(files, self.a)))
        require(r, "File unavailable.", 404)
        return r

    def related(self, r):
        if not r:
            return {}
        if r["entity"] == "employees":
            evidence = self.query("evidence", {"employee_id": r["id"]}, limit=10000)
            return {
                "evidence": list(
                    {
                        x["kind"]: x
                        for x in sorted(evidence, key=lambda i: i.get("uploaded_at", 0))
                    }.values()
                )
            }
        if r.get("employee_id"):
            return {"employee": self.get("employees", r["employee_id"])}
        return {}
