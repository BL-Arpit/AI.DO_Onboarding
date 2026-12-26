"""Exercise setup, replay and tenant cleanup on disposable SQLite. No mail is sent."""

import sqlite3
import pytest
from fastapi.testclient import TestClient
from aido.identity.auth import ph, buckets
from aido.storage.database import jobs, settings, select
from main import app
from migrate import upgrade
from reset_db import reset
from aido.company.first_run import complete


@pytest.mark.parametrize("legacy", [True, False])
def test_first_run(tmp_path, monkeypatch, legacy):
    buckets.clear()
    url = "sqlite:///" + str(tmp_path / "workspace.db")
    with sqlite3.connect(tmp_path / "workspace.db") as conn:
        conn.executescript(open("tests/existing-sqlite.sql").read())
        if not legacy:
            conn.execute("DROP TABLE employees")
        for tenant in ("one", "two"):
            conn.execute(
                "INSERT INTO users(id,name,email,password,role,tenant_id) VALUES(?,?,?,?,?,?)",
                (
                    tenant,
                    "Admin",
                    tenant + "@example.org",
                    ph.hash("SyntheticPass123"),
                    "super_admin",
                    tenant,
                ),
            )
    monkeypatch.delenv("AIDO_RESET_CONFIRM", raising=False)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("DATABASE_LAYOUT", "existing")
    monkeypatch.setenv("SMTP_HOST", "localhost")
    monkeypatch.setenv("SMTP_FROM", "test@example.org")
    monkeypatch.setenv("SUPER_ADMIN_EMAIL", "one@example.org")
    monkeypatch.setattr("main.deliver", lambda db, batch: None)
    upgrade(url)
    with TestClient(app) as cl:
        r = cl.post(
            "/api/auth/login",
            json={"email": "one@example.org", "password": "SyntheticPass123"},
        )
        cl.headers["x-csrf-token"] = r.json()["csrf_token"]
        db = app.state.db
        md = cl.get("/api/auth/session").json()["setup"]["template"]
        assert cl.get("/api/schema").status_code == 409
        assert cl.get("/api/chat").status_code == 409

        def send(text):
            return cl.post("/api/setup", json={"markdown": text, "confirm": True})

        assert send(md).status_code == 422
        for value in [
            "Acme",
            "12 Main Road",
            "Sam",
            "Mumbai",
            "HR",
            "Lead",
            "Lead to HR",
            "Sam",
            "sam@example.org",
            "Kim",
            "kim@example.org",
            "Chris",
            "chris@example.org",
        ]:
            import re

            md = re.sub(r"\[[^\]]+\]", value, md, count=1)
        assert send(md.replace("kim@example.org", "two@example.org")).status_code == 409
        with db.engine.connect() as c:
            assert not complete(c, "one")
            assert not c.scalar(select(settings.c.id))
            assert len(c.execute(select(db.users)).all()) == 2
        md = md.replace("Table: None", "Table: equipment | asset text, issued date")
        def preview(text):
            return cl.post("/api/setup", json={"markdown": text})

        single = md.replace("Chris | chris@example.org", "None")
        assert preview(single).json() == {"accounts": 2, "invites": ["sam@example.org", "kim@example.org"]}
        merged = md.replace("Chris | chris@example.org", "Kim | KIM@example.org")
        assert preview(merged).json() == preview(single).json()
        assert preview(single.replace("to approve: No", "to approve: Yes")).status_code == 422
        assert preview(md.replace("to approve: No", "to approve: Yes")).is_success
        owner = single.replace("Kim | kim@example.org", "None").replace("manage HR: No", "manage HR: Yes")
        assert preview(owner).json()["invites"] == ["sam@example.org"]
        with db.engine.connect() as c:
            assert not c.scalar(select(jobs))
            assert not c.scalar(select(settings))
            assert len(c.execute(select(db.users)).all()) == 2
        r = send(md)
        assert r.json() == {"queued": 3}, r.text
        assert send(md).status_code == 409
        assert cl.get("/api/schema").json()["company"]["name"] == "Acme"
        assert "setup" not in cl.get("/api/auth/session").json()
        from aido.company.company_tables import prefix
        from sqlalchemy import inspect

        tables = inspect(db.engine).get_table_names()
        assert prefix("one") + "equipment" in tables
        assert prefix("one") + "employees" in tables
        from aido.storage.repository import Repository

        with db.engine.begin() as c:
            repo = Repository(db, c, dict(tenant="one", id="one", role="super_admin"))
            record = dict(
                id="e1",
                owner="one",
                version=0,
                entity="employees",
                name="Sam",
                email="sam@example.org",
                phone="123",
                department="HR",
                status="draft",
            )
            repo.save(record)
            assert repo.get("employees", "e1")["department"] == "HR"
        editor = cl.get("/api/setup").json()
        change = dict(
            markdown=editor["template"].replace(
                "asset text", "asset text, cost number"
            ),
            revision=editor["revision"],
            confirm=True,
        )
        response = cl.post("/api/setup", json=change)
        assert response.json() == {"queued": 0}, response.text
        assert cl.post("/api/setup", json=change).status_code == 409
        assert "cost" in [
            col["name"]
            for col in inspect(db.engine).get_columns(prefix("one") + "equipment")
        ]
        with db.engine.connect() as c:
            repo = Repository(db, c, dict(tenant="one", id="one", role="super_admin"))
            assert repo.get("employees", "e1")["department"] == "HR"
        monkeypatch.setenv("AIDO_RESET_ID", "reset-" + "a" * 32)
        monkeypatch.setenv("AIDO_RESET_CONFIRM", "PURGE_KEEP_SUPER_ADMIN")
        with db.engine.begin() as c:
            assert len(c.execute(select(jobs)).all()) == 3
            reset(c)
            assert not complete(c, "one")
            assert not c.scalar(select(settings.c.id))
            assert not inspect(c).has_table(prefix("one") + "equipment")
            assert set(c.scalars(select(db.users.c.id))) == {"one", "two"}
