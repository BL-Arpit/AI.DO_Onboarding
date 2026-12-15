"""Fresh and Antigravity-era engine schemas on SQLite and real local PostgreSQL."""

import json
import os
from pathlib import Path

import pytest

from app.engine import jobs, storage
from app.repositories.database import connection

LEGACY = json.loads((Path(__file__).parent / "golden/agent_v2_legacy_schema.json").read_text())[
    "tables"
]
PENDING = "CREATE TABLE pending_actions(token TEXT PRIMARY KEY,actor_id INTEGER NOT NULL,action TEXT NOT NULL,payload TEXT NOT NULL,expires_at DOUBLE PRECISION NOT NULL)"
SAMPLES = {
    "meta_entities": dict(
        id="entity-old",
        tenant_id="company-old",
        key="employee",
        label="Employees",
        table_name="employees",
        created_at=1,
    ),
    "meta_fields": dict(
        id="field-old",
        tenant_id="company-old",
        entity_key="employee",
        key="custom_field",
        label="Keep me",
        field_type="text",
        created_at=1,
    ),
    "meta_relations": dict(
        id="relation-old",
        tenant_id="company-old",
        source_entity="employee",
        target_entity="user",
        relation_key="manager",
    ),
    "meta_actions": dict(
        id="action-old",
        tenant_id="company-old",
        key="old_action",
        label="Old action",
        entity_key="employee",
    ),
    "meta_views": dict(
        id="view-old",
        tenant_id="company-old",
        key="old_view",
        title="Old view",
        entity_key="employee",
    ),
    "meta_workflows": dict(
        id="workflow-old", tenant_id="company-old", key="onboarding", entity_key="employee"
    ),
    "document_requirements": dict(
        id="document-old", tenant_id="company-old", key="pan", label="PAN"
    ),
    "policy_rules": dict(
        id="policy-old",
        tenant_id="company-old",
        role="hr_admin",
        resource="employee",
        action="read",
    ),
    "config_versions": dict(
        tenant_id="company-old",
        version=7,
        company_md="Keep original settings",
        rules_md="Keep original rules",
        actor="old-admin",
        created_at=1,
    ),
    "jobs": dict(
        id="old-mail",
        tenant_id="company-old",
        kind="invitation",
        payload_json='{"preserve":"old pending work"}',
        run_after=1,
        created_at=1,
        updated_at=1,
    ),
    "agent_traces": dict(
        id="trace-old",
        tenant_id="company-old",
        user_id="old-admin",
        conversation_id="old-thread",
        created_at=1,
    ),
    "pending_actions": dict(
        token="old-token", actor_id=123, action="old-action", payload="{}", expires_at=9999999999
    ),
}


@pytest.fixture(scope="module")
def local_postgres(tmp_path_factory):
    if os.getenv("RUN_LOCAL_POSTGRES") != "1":
        pytest.skip("Set RUN_LOCAL_POSTGRES=1 with the optional pgserver package")
    # TCP-only local server: some sandboxes intentionally disable Unix sockets.
    import importlib.util
    import subprocess
    import time

    import psycopg

    spec = importlib.util.find_spec("pgserver")
    if spec is None:
        pytest.skip("Install the optional pgserver binary package for this check")
    binaries = Path(spec.origin).parent / "pginstall/bin"
    root = tmp_path_factory.mktemp("postgres")
    data = root / "data"
    subprocess.run(
        [
            str(binaries / "initdb"),
            "-D",
            str(data),
            "--auth=trust",
            "--no-locale",
            "--encoding=UTF8",
            "-U",
            "aido_migration_test",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    port = os.getenv("AIDO_LOCAL_PG_PORT", "34711")
    assert port.isdigit()
    log = (root / "server.log").open("w")
    server = subprocess.Popen(
        [
            str(binaries / "postgres"),
            "-D",
            str(data),
            "-h",
            "127.0.0.1",
            "-p",
            port,
            "-k",
            "",
            "-c",
            "shared_buffers=16MB",
            "-c",
            "max_connections=10",
        ],
        stdout=log,
        stderr=log,
    )
    uri = f"postgresql://aido_migration_test@127.0.0.1:{port}/postgres"
    try:
        deadline = time.monotonic() + 15
        while True:
            try:
                with psycopg.connect(uri, connect_timeout=1):
                    break
            except psycopg.OperationalError:
                if server.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError(
                        "Local PostgreSQL did not start: " + (root / "server.log").read_text()
                    )
                time.sleep(0.1)
        yield uri
    finally:
        server.terminate()
        server.wait(timeout=10)
        log.close()


@pytest.fixture(params=["sqlite", "postgres"])
def database(request, tmp_path, monkeypatch):
    for name in (
        "DATABASE_URL",
        "POSTGRES_URL",
        "POSTGRESQL_URL",
        "MONGODB_URI",
        "QDRANT_URL",
        "SUPER_ADMIN_EMAIL",
        "SUPER_ADMIN_PASSWORD",
        "TEST_HR_EMAIL",
        "TEST_HR_PASSWORD",
        "AIDO_RESET_ID",
        "AIDO_RESET_CONFIRM",
    ):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("APP_ENV", "demo")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "db.sqlite"))
    monkeypatch.setenv("APP_SECRET", "migration-test-secret-" + "x" * 40)
    monkeypatch.setenv("APP_URL", "http://testserver")
    monkeypatch.setenv("TRUSTED_HOSTS", "testserver")
    monkeypatch.setenv("DOCUMENT_MODE", "mock_pan")
    monkeypatch.setenv("BOOTSTRAP_EMAIL", "migration-owner@example.org")
    monkeypatch.setenv("BOOTSTRAP_PASSWORD", "migration-password-123")
    monkeypatch.setenv("FEATURE_AGENT_V2", "true")
    for name in (
        "FEATURE_GOOGLE_LOGIN",
        "FEATURE_OFFER_LETTER",
        "FEATURE_COMPANY_CONFIG_MD",
        "FEATURE_SHEET_VIEWER",
    ):
        monkeypatch.setenv(name, "false")
    if request.param == "postgres":
        uri = request.getfixturevalue("local_postgres")
        import psycopg

        with psycopg.connect(uri, autocommit=True) as db:
            db.execute("DROP SCHEMA public CASCADE")
            db.execute("CREATE SCHEMA public")
        monkeypatch.setenv("DATABASE_URL", uri)
    yield request.param


def insert(db, table, values):
    db.execute(
        "INSERT INTO "
        + table
        + "("
        + ",".join(values)
        + ") VALUES("
        + ",".join("?" for _ in values)
        + ")",
        tuple(values.values()),
    )


def make_legacy():
    snapshots = {}
    with connection() as db:
        for ddl in LEGACY:
            db.execute(ddl)
        db.execute(PENDING)
        db.execute("CREATE TABLE core_sentinel(id TEXT PRIMARY KEY,data TEXT NOT NULL)")
        db.execute("INSERT INTO core_sentinel VALUES('employee-document','unchanged')")
        for table, values in SAMPLES.items():
            insert(db, table, values)
            snapshots[table] = dict(db.execute("SELECT * FROM " + table).fetchone())
    return snapshots


def test_fresh_schema_and_repeat_initialization(database):
    storage.initialize()
    storage.initialize()
    with connection() as db:
        assert {"id", "user_id", "expires", "policy_version"} <= storage.columns(
            db, "pending_actions"
        )
        assert {"available", "payload", "idem", "lease_until"} <= storage.columns(db, "jobs")
        assert db.execute("SELECT count(*) AS n FROM agent_schema_migrations").fetchone()["n"] == 0


def test_full_legacy_schema_preserved_and_new_queue_works(database, monkeypatch):
    snapshots = make_legacy()
    storage.initialize()
    storage.initialize()
    with connection() as db:
        migrated = [dict(r) for r in db.execute("SELECT * FROM agent_schema_migrations")]
        assert len(migrated) == len(SAMPLES)
        for entry in migrated:
            assert entry["row_count"] == 1
            archived = dict(db.execute("SELECT * FROM " + entry["archive_table"]).fetchone())
            assert archived == snapshots[entry["source_table"]]
        assert (
            db.execute("SELECT data FROM core_sentinel WHERE id='employee-document'").fetchone()[
                "data"
            ]
            == "unchanged"
        )
        assert db.execute("SELECT count(*) AS n FROM config_versions").fetchone()["n"] == 0
        assert db.execute("SELECT count(*) AS n FROM jobs").fetchone()["n"] == 0
        # Fresh composite tenant keys work even though old PK/index names remain.
        db.execute("INSERT INTO meta_entities VALUES('one','employees','{}')")
        db.execute("INSERT INTO meta_entities VALUES('two','employees','{}')")
        identifier = jobs.enqueue(db, "one", "migration-test", {"record": "new"}, "same-key")
        assert (
            jobs.enqueue(db, "one", "migration-test", {"record": "new"}, "same-key") == identifier
        )
    calls = []
    monkeypatch.setitem(
        jobs.HANDLERS, "migration-test", lambda *args: calls.append(args) or {"done": True}
    )
    assert jobs.run_one()["status"] == "completed"
    assert jobs.run_one() is None
    assert len(calls) == 1  # Archived legacy invitation was not delivered.


def test_partial_current_queue_gets_missing_operational_columns(database):
    with connection() as db:
        db.execute(
            "CREATE TABLE jobs(id TEXT PRIMARY KEY,tenant_id TEXT NOT NULL,kind TEXT NOT NULL,payload TEXT NOT NULL,idem TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'pending',attempts INTEGER NOT NULL DEFAULT 0)"
        )
        insert(
            db, "jobs", dict(id="current", tenant_id="one", kind="test", payload="{}", idem="key")
        )
    storage.initialize()
    storage.initialize()
    with connection() as db:
        row = dict(db.execute("SELECT * FROM jobs WHERE id='current'").fetchone())
        assert row["payload"] == "{}" and row["available"] == 0 and row["lease_until"] == 0
        assert db.execute("SELECT count(*) AS n FROM agent_schema_migrations").fetchone()["n"] == 0
        assert jobs.enqueue(db, "one", "test", {}, "key") == "current"


def test_unrecognized_schema_rolls_back_archives_instead_of_losing_data(database):
    with connection() as db:
        db.execute(next(ddl for ddl in LEGACY if "CREATE TABLE IF NOT EXISTS jobs (" in ddl))
        insert(db, "jobs", SAMPLES["jobs"])
        db.execute("CREATE TABLE policy_rules(unrecognized TEXT)")
    with pytest.raises(RuntimeError, match="Migration rolled back"):
        storage.initialize()
    with connection() as db:
        assert "run_after" in storage.columns(db, "jobs")
        assert db.execute("SELECT id FROM jobs").fetchone()["id"] == "old-mail"
        assert not storage.columns(db, "aido_legacy_v2_jobs")


def test_application_startup_normalizes_legacy_schema_before_core(database):
    snapshots = make_legacy()
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as client:
        assert client.get("/health/ready").status_code == 200
        login = client.post(
            "/api/auth/login",
            json={"email": "migration-owner@example.org", "password": "migration-password-123"},
        )
        assert login.status_code == 200, login.text
    with connection() as db:
        assert dict(db.execute("SELECT * FROM aido_legacy_v2_jobs").fetchone()) == snapshots["jobs"]
        assert storage.columns(db, "users") and storage.columns(db, "employees")
