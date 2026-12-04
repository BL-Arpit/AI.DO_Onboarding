"""Idempotent additive migrations, activated only for opt-in features."""

from app.core.features import flags
from app.repositories.database import PostgresConnection, connection

STATUS_COLUMNS = {
    "employment_status": "TEXT NOT NULL DEFAULT 'active' CHECK (employment_status IN ('active','inactive'))",
    "status_reason": "TEXT CHECK (status_reason IS NULL OR status_reason IN ('pending_verification','offboarded','hr_deactivated'))",
    "status_changed_at": "DOUBLE PRECISION",
    "status_changed_by": "TEXT",
}


def initialize():
    if not any(flags().values()):
        return
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        for table in ("users", "employees"):
            existing = (
                set()
                if isinstance(db, PostgresConnection)
                else {r["name"] for r in db.execute("PRAGMA table_info(" + table + ")")}
            )
            for column, kind in STATUS_COLUMNS.items():
                if isinstance(db, PostgresConnection):
                    db.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {kind}")
                elif column not in existing:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")

        # Existing accounts are onboarded password accounts; only newly invited
        # users opt into the token flow. Never lock anyone out during backfill.
        columns = {
            "invitation_status": "TEXT NOT NULL DEFAULT 'onboarded'",
            "password_set": "INTEGER NOT NULL DEFAULT 1",
            "google_link_blocked": "INTEGER NOT NULL DEFAULT 0",
        }
        existing = (
            set()
            if isinstance(db, PostgresConnection)
            else {r["name"] for r in db.execute("PRAGMA table_info(users)")}
        )
        for column, kind in columns.items():
            if isinstance(db, PostgresConnection):
                db.execute(f"ALTER TABLE users ADD COLUMN IF NOT EXISTS {column} {kind}")
            elif column not in existing:
                db.execute(f"ALTER TABLE users ADD COLUMN {column} {kind}")
