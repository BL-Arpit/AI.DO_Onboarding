"""Explicit SQL -> safe business vector backfill/retry, without changing records."""

from dotenv import load_dotenv

from app.core.config import ROOT
from app.repositories.database import connection
from app.services.context_index import drain, enqueue, initialize

load_dotenv(ROOT / ".env")
initialize()
with connection() as db:
    tenants = set()
    for table, kind in (("users", "account"), ("employees", "employee")):
        for row in db.execute("SELECT id,tenant_id FROM " + table).fetchall():
            enqueue(db, kind, row["id"], row["tenant_id"])
            tenants.add(row["tenant_id"])
for tid in tenants:
    print(tid, drain(tid, limit=100))
