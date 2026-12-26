"""Expand only the known legacy users role list, preserving unrelated checks."""
import re
from alembic import op

revision = "002_setup_roles"
down_revision = "001"


def upgrade():
    """Expand only a recognized PostgreSQL role constraint and preserve unrelated checks."""
    conn = op.get_bind()
    if conn.dialect.name != "postgresql":
        return
    definition = conn.exec_driver_sql("""
        SELECT pg_get_expr(conbin, conrelid)
        FROM pg_constraint WHERE conrelid = 'users'::regclass
          AND conname='users_role_check' AND contype='c'
    """).scalar()
    if not definition:
        return
    # Match only a simple PostgreSQL ANY list of allowed role literals.
    compact = re.sub(r"\s+", "", definition)
    if not re.fullmatch(r"\(role=ANY\(ARRAY\['[a-z_]+'::text(?:,'[a-z_]+'::text)*\]\)\)", compact):
        return
    prior = set(re.findall("'([a-z_]+)'", definition))
    if prior not in ({"owner","hr_admin","employee"}, {"owner","hr_admin","employee","super_admin"}):
        return
    conn.exec_driver_sql("""
        ALTER TABLE users DROP CONSTRAINT users_role_check,
        ADD CONSTRAINT users_role_check CHECK
        (role IN ('super_admin','owner','hr_admin','hr_approver','operation','recruiter','employee')) NOT VALID
    """)
