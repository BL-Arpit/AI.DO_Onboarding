"""Build only approved, tenant-namespaced tables. No raw SQL from Markdown."""

import re
import sqlalchemy as sa
from database import require, sha

TYPES = {"text": sa.Text, "number": sa.Numeric, "date": sa.Date, "yes_no": sa.Boolean}


def prefix(tenant):
    return "aido_co_" + sha(tenant)[:24] + "_"


def identifier(value):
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
                kind in TYPES and label not in result[key] and len(result[key]) < 100,
                "Check column names and types in " + key,
                422,
            )
            result[key][label] = kind
    return result


def relation(tenant, name, fields):
    identifier(name)
    return sa.Table(
        prefix(tenant) + name,
        sa.MetaData(),
        sa.Column("record_id", sa.String, primary_key=True),
        *(sa.Column(identifier(k), TYPES[v]) for k, v in fields.items()),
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
    for name, fields in tables.items():
        t = relation(tenant, name, fields)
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
                c.exec_driver_sql(f'ALTER TABLE "{t.name}" ADD COLUMN {ddl}')


def employee_table(repo):
    keys = repo.cfg.get("employee_columns")
    return (
        relation(repo.tenant, "employees", {k: "text" for k in keys}) if keys else None
    )


def save_fields(c, t, key, data):
    from sqlalchemy.dialects import postgresql, sqlite

    insert = postgresql.insert if c.dialect.name == "postgresql" else sqlite.insert
    values = {k: data.pop(k) for k in list(data) if k in t.c and k != "record_id"}
    if values:
        stmt = insert(t).values(record_id=key, **values)
        c.execute(stmt.on_conflict_do_update(index_elements=["record_id"], set_=values))
