"""Upgrade the Python-owned schema before serving existing workspaces."""

import os
from pathlib import Path
from alembic import command
from alembic.config import Config
from aido.storage.database import connect


def upgrade(url):
    """Serialize PostgreSQL upgrades, check the guarded reset and advance Alembic to head."""
    engine = connect(url)
    try:
        with engine.begin() as c:
            if c.dialect.name == "postgresql":
                c.exec_driver_sql("SELECT pg_advisory_xact_lock(18209124)")
            from reset_db import reset

            reset(c)
            cfg = Config()
            cfg.set_main_option(
                "script_location", str(Path(__file__).parent / "migrations")
            )
            cfg.attributes["connection"] = c
            command.upgrade(cfg, "head")
    finally:
        engine.dispose()


if __name__ == "__main__" and os.getenv("DATABASE_LAYOUT", "existing") == "existing":
    upgrade(os.environ["DATABASE_URL"])
