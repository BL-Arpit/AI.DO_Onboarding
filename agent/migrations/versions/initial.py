"""Adopt existing Python tables without dropping host data. Add lookup and uniqueness indexes."""

import sqlalchemy as sa
from alembic import op
from aido.storage.database import meta

revision = "001"
down_revision = None


def upgrade():
    """Adopt existing host tables and add application storage and indexes."""
    c = op.get_bind()
    existing = set(sa.inspect(c).get_table_names())
    if "users" not in existing:
        raise RuntimeError("Expected existing AI.DO users.")
    if "aido_py_threads" in existing and not any(
        x["name"] == "created" for x in sa.inspect(c).get_columns("aido_py_threads")
    ):
        op.add_column(
            "aido_py_threads", sa.Column("created", sa.BigInteger, server_default="0")
        )
    meta.create_all(c)
    for table in meta.tables.values():
        for index in table.indexes:
            index.create(c, checkfirst=True)
    employee_columns = {col["name"] for col in sa.inspect(c).get_columns("employees")} if "employees" in existing else set()
    if {"tenant_id", "user_id", "deleted_at"} <= employee_columns:
        c.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_aido_employee_user ON employees(tenant_id,user_id) WHERE deleted_at IS NULL AND user_id IS NOT NULL"
        )
    for entity, field in [("workflows", "definition"), ("evidence", "sha")]:

        def value(k):
            """Build the dialect-specific JSON field expression used by the index."""
            return (
                f"(payload::json ->> '{k}')"
                if c.dialect.name == "postgresql"
                else f"json_extract(payload,'$.{k}')"
            )

        c.exec_driver_sql(f"""CREATE UNIQUE INDEX IF NOT EXISTS uq_aido_{entity}
            ON aido_py_records(tenant,{value('employee_id')},{value(field)})
            WHERE entity='{entity}' AND archived=0""")
