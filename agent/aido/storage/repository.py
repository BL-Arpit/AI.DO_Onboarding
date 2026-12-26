"""Read and write scoped records with optimistic versions and existing employee column mappings."""

from aido.observability import telemetry as obs
from aido.company.company_tables import employee_table, save_fields


import json
from sqlalchemy import select, cast, JSON, Text, func
from aido.storage.database import decode, files, now, one, records, require, rules, scoped
from aido.identity.policy import grant


class Repository:
    """Read and persist records within one authorized tenant transaction."""

    def __init__(self, db, c, a, *, preload=None):
        """Bind record access to the actor and reuse preloaded settings for the same tenant."""
        self.db, self.c, self.a = db, c, a
        self.tenant = a["tenant"]
        if preload and self.tenant in preload:
            self._cfg, self._revision = preload[self.tenant]

    @property
    def cfg(self):
        """Load company settings once for this repository and retain their revision."""
        if not hasattr(self, "_cfg"):
            self._cfg, self._revision = self.db.company_config(self.c, self.tenant)
        return self._cfg

    @property
    def revision(self):
        """Return the revision associated with the loaded configuration."""
        _ = self.cfg
        return self._revision

    @obs.traced("record.query")
    def query(self, entity, where=None, archived=False, limit=100):
        """Apply row visibility and filters consistently to both storage layouts."""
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
        extension = employee_table(self) if entity == "employees" else None
        if extension is not None:
            q = q.outerjoin(extension, extension.c.record_id == t.c.id).add_columns(
                *(col.label("custom_" + col.name) for col in extension.c if col.name != "record_id")
            )
        if not archived:
            q = q.where(t.c.deleted_at.is_(None) if native else t.c.archived == 0)
        if scope == "self":
            q = q.where((t.c.user_id if native else t.c.owner) == self.a["id"])
        if where and "id" in where:
            q = q.where(t.c.id == where["id"])
        for field, value in (where or {}).items():
            if native and field in {"name", "email", "phone", "status"} and field in t.c:
                q = q.where(t.c[field] == value)
            elif (
                not native
                and field in {"employee_id", "definition", "kind", "sha"}
                and isinstance(value, str)
            ):
                q = q.where(
                    cast(t.c.payload, JSON)[field].as_string() == value
                    if self.c.dialect.name == "postgresql"
                    else func.json_extract(t.c.payload, "$." + field) == value
                )
        resource, action = {
            "offers": ("action:offer.read", "execute"),
            "evidence": ("employees", "read"),
        }.get(entity, (entity, "read"))
        if (
            native
            and not where
            and isinstance(limit, int)
            and grant(self.db, self.c, self.a, resource, action, None)
        ):
            q = q.limit(limit)
        out = []
        for item in self._candidates(
            q.order_by(t.c.id), native, extension, entity, scope, archived, where
        ):
            if not grant(self.db, self.c, self.a, resource, action, item["owner"]):
                continue
            if all(item.get(k) == v for k, v in (where or {}).items()):
                out.append(item)
            if len(out) >= limit:
                return out
        return out

    def _candidates(self, q, native, extension, entity, scope, archived, where):
        """Yield current records before eligible legacy rows, stopping at the caller's limit."""
        for r in self.c.execute(q).mappings():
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
            if extension is not None:
                for key in self.cfg["employee_columns"]:
                    if r["custom_" + key] is not None:
                        item[key] = r["custom_" + key]
            yield item
        if not native and self.db.prior_records is not None:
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
                yield {
                    **decode(row.data),
                    "entity": entity,
                    "owner": row.owner,
                    "id": row.id,
                    "version": row.version,
                    "archived": bool(row.archived),
                }

    def get(self, entity, key, archived=False):
        """Find exactly one visible record without disclosing hidden IDs."""
        found = self.query(entity, {"id": key}, archived, 1)
        require(found, "Record unavailable.", 404)
        return found[0]

    @obs.traced("record.save")
    def save(self, r):
        """Write the record and its extension under the same version check."""
        native = r["entity"] == "employees" and self.db.employees is not None
        t = self.db.employees if native else records
        version = r["version"]
        data = {k: v for k, v in r.items() if k not in ("entity", "owner", "id", "version", "archived")}
        extension = employee_table(self) if r["entity"] == "employees" else None
        if extension is not None:
            save_fields(self.c, extension, r["id"], data)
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
                deleted_at=now() if r.get("archived") else None,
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

    def offer_for_file(self, key):
        """Find a visible offer associated with the requested file."""
        for table, column in [(records, "payload"), (self.db.prior_records, "data")]:
            if table is None:
                continue
            q = select(table.c.id).where(
                table.c.tenant == self.tenant,
                table.c.entity == "offers",
                cast(table.c[column], Text).contains(key, autoescape=True),
            )
            for offer in self.c.execute(q):
                if any(
                    key in item.get("files", [])
                    for item in self.query("offers", {"id": offer.id}, limit=1)
                ):
                    return True
        return False

    @obs.traced("document.read")
    def blob(self, key):
        """Load a file after checking tenant and actor ownership."""
        obs.annotate(file_ref=obs.file_ref(key))
        r = one(self.c, select(files).where(files.c.id == key, scoped(files, self.a)))
        require(r, "File unavailable.", 404)
        return r

    def related(self, r):
        """Collect records needed to evaluate business rules for the current entity."""
        if not r:
            return {}
        if r["entity"] == "employees":
            evidence = self.query("evidence", {"employee_id": r["id"]}, limit=10000)
            return {
                "evidence": list(
                    {
                        x["kind"]: x for x in sorted(evidence, key=lambda i: i.get("uploaded_at", 0))
                    }.values()
                )
            }
        if r.get("employee_id"):
            return {"employee": self.get("employees", r["employee_id"])}
        return {}
