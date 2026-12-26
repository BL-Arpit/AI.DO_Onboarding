"""Build only approved, tenant-namespaced tables. No raw SQL from Markdown."""

import re
import sqlalchemy as sa
from aido.storage.database import require, sha

TYPES = {"text": sa.Text, "number": sa.Numeric, "date": sa.Date, "yes_no": sa.Boolean}


def prefix(tenant):
    """Derive a stable table prefix for one tenant."""
    return "aido_co_" + sha(tenant)[:24] + "_"


def identifier(value):
    """Reject unsafe or reserved SQL identifiers before constructing table metadata."""
    require(
        re.fullmatch("[a-z][a-z0-9_]{0,28}", value)
        and value
        not in {
            "id",
            "tenant",
            "tenant_id",
            "record_id",
            "tableoid",
            "xmin",
            "xmax",
            "cmin",
            "cmax",
            "ctid",
            "oid",
        },
        f"Use a short lowercase name with underscores: {value}",
        422,
    )
    return value


def definitions(lines):
    """Parse service table declarations into validated field and type mappings."""
    result = {}
    for line in lines:
        if line.lower() == "none":
            continue
        name, _, fields = line.partition("|")
        key = identifier(name.strip())
        require(
            key not in result and key != "employees" and len(result) < 20,
            "Repeated or reserved table name, or over 20 tables.",
            422,
        )
        result[key] = {}
        for spec in fields.split(","):
            label, _, kind = spec.strip().partition(" ")
            label = identifier(label)
            kind = kind.strip() or "text"
            require(
                (kind in TYPES or kind.startswith("ref:")) and label not in result[key] and len(result[key]) < 100,
                "Check column names and types in " + key,
                422,
            )
            result[key][label] = kind
    for fields in result.values():
        for kind in fields.values():
            if kind.startswith("ref:"):
                target=identifier(kind[4:])
                require(target=="employees" or target in result, "Unknown linked table: "+target,422)
    ordered(result)
    return result


def ordered(tables):
    """Order tables after their dependencies and reject circular references."""
    from graphlib import TopologicalSorter, CycleError
    deps={name: {kind[4:] for kind in fields.values() if kind.startswith("ref:")}
          for name,fields in tables.items()}
    deps["employees"]=set()
    try:
        return list(TopologicalSorter(deps).static_order())
    except CycleError:
        require(False,"Circular references are not supported.",422)


def relation(tenant, name, fields):
    """Build SQLAlchemy metadata for one tenant's service table."""
    identifier(name)
    return sa.Table(
        prefix(tenant) + name,
        sa.MetaData(),
        sa.Column("record_id", sa.String, primary_key=True),
        *(sa.Column(identifier(k), sa.String if v.startswith("ref:") else TYPES[v]) for k, v in fields.items()),
    )


def build(c, tenant, cfg, legacy, previous):
    """Add fields in the settings transaction. Retain existing columns and types."""
    tables = dict(cfg["service_tables"])
    tables["employees"] = {
        f["key"]: "text"
        for f in cfg["fields"]
        if not f.get("archived")
        and not (legacy and f["key"] in {"name", "email", "phone"})
    }
    cfg["employee_columns"] = list(tables["employees"])
    for name in ordered(cfg["service_tables"]):
        fields=tables[name]
        t=relation(tenant,name,fields)
        for col,kind in fields.items():
            if kind.startswith("ref:"):
                target=prefix(tenant)+identifier(kind[4:])
                if target not in t.metadata.tables:
                    sa.Table(target,t.metadata,sa.Column("record_id",sa.String,primary_key=True))
                t.append_constraint(sa.ForeignKeyConstraint([col],[target+".record_id"]))
        inspector = sa.inspect(c)
        if not inspector.has_table(t.name):
            t.create(c)
            continue
        require(
            ("employee_columns" in previous and name == "employees")
            or name in previous.get("service_tables", {}),
            "Another table already uses this name. Choose another table name.",
            409,
        )
        existing = {x["name"] for x in inspector.get_columns(t.name)}
        for col in t.c:
            if col.name not in existing:
                # Both identifiers pass a strict allowlist and are quoted by SQLAlchemy.
                ddl = sa.schema.CreateColumn(col).compile(dialect=c.dialect)
                if fields.get(col.name, "").startswith("ref:"):
                    target=prefix(tenant)+identifier(fields[col.name][4:])
                    ddl=f'{ddl} REFERENCES "{target}" ("record_id")'
                c.exec_driver_sql(f'ALTER TABLE "{t.name}" ADD COLUMN {ddl}')


def employee_table(repo):
    """Resolve the optional employee extension table for this repository."""
    keys = repo.cfg.get("employee_columns")
    return (
        relation(repo.tenant, "employees", {k: "text" for k in keys}) if keys is not None else None
    )


def save_fields(c, t, key, data):
    """Move custom fields out of the base record and upsert them in the same transaction."""
    from sqlalchemy.dialects import postgresql, sqlite

    insert = postgresql.insert if c.dialect.name == "postgresql" else sqlite.insert
    values = {k: data.pop(k) for k in list(data) if k in t.c and k != "record_id"}
    if not values:
        c.execute(insert(t).values(record_id=key).on_conflict_do_nothing())
    else:
        stmt = insert(t).values(record_id=key, **values)
        c.execute(stmt.on_conflict_do_update(index_elements=["record_id"], set_=values))


def catalog(repo):
    """Only the tenant's schema administrators can browse custom business data."""
    if repo.a["role"] not in ("super_admin","owner"):
        return {}
    return repo.cfg.get("service_tables",{})


def query(repo, args):
    """Select approved fields only. All filter values are bound parameters."""
    from datetime import date
    from decimal import Decimal, InvalidOperation
    name=args["table"]
    fields=catalog(repo).get(name)
    require(fields is not None,"Table unavailable.",403)
    t=relation(repo.tenant,name,fields)
    cols=args.get("columns") or list(t.c.keys())
    require(all(k in t.c for k in cols),"Unknown column.",422)
    count=args.get("count",False)
    q=sa.select(sa.func.count()).select_from(t) if count else sa.select(*(t.c[k] for k in cols))
    for term in args.get("filters",[]):
        k=term["column"]
        require(k in t.c,"Unknown filter column.",422)
        v=term["value"]
        kind=fields.get(k,"text")
        try:
            if kind=="date":
                v=date.fromisoformat(v)
            elif kind=="number":
                v=Decimal(v)
                require(v.is_finite() and abs(v.adjusted())<1000,"Invalid number.",422)
            elif kind=="yes_no":
                require(v.lower() in ("true","false","yes","no"),"Expected yes or no.",422)
                v=v.lower() in ("true","yes")
        except (ValueError,InvalidOperation):
            require(False,"Invalid filter value.",422)
        col=t.c[k]
        test={"eq":col.__eq__, "ne":col.__ne__, "gt":col.__gt__, "lt":col.__lt__,
              "gte":col.__ge__, "lte":col.__le__}[term["op"]]
        q=q.where(test(v))
    if count:
        return [{"count":repo.c.scalar(q)}]
    q=q.order_by(t.c.record_id).limit(min(100,max(1,args.get("limit",25)))).offset(args.get("offset",0))
    return [{k:str(v) if isinstance(v,(date,Decimal)) else v for k,v in row.items()}
            for row in repo.c.execute(q).mappings()]


def direct_read(repo, text):
    """Answer explicit catalog and table requests even when a provider is offline."""
    names = catalog(repo)
    if not names:
        return None
    prompt = text.lower().strip().rstrip("?.!")
    if re.fullmatch(r"(show|list)( me)?( the| my| all)?( company| custom)? tables", prompt):
        rows = [{"table":k,"columns":", ".join(v)} for k,v in names.items()]
        return "Configured tables", [{"type":"runtime_table","title":"Company tables","rows":rows}], {}
    match = re.fullmatch(r"(show|list|view|count)(?: me)? (?:the |all )?([a-z0-9_ ]+?)(?: table)?", prompt)
    if not match:
        return None
    name = match[2].replace(" ", "_")
    if name not in names:
        return None
    from aido.storage.database import log
    rows = query(repo, {"table":name, "count":match[1]=="count"})
    log(repo.c, repo.a, "company.table.read", {"table":name,"rows":len(rows)})
    if not rows:
        return f"{name} has no records yet.", [], {}
    return name.replace("_"," ").title(), [{"type":"runtime_table","title":name,"rows":rows}], {}
