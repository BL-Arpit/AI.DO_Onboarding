"""Tenant-scoped catalog tables, additive migrations, and loaders (SQLite + Postgres)."""

import json
import secrets
import time

from app.repositories.database import PostgresConnection, connection

CATALOG_TABLES = (
    """CREATE TABLE IF NOT EXISTS meta_entities (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        key TEXT NOT NULL,
        label TEXT NOT NULL,
        table_name TEXT NOT NULL,
        archived INTEGER NOT NULL DEFAULT 0,
        created_at DOUBLE PRECISION NOT NULL,
        UNIQUE(tenant_id, key)
    )""",
    """CREATE TABLE IF NOT EXISTS meta_fields (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        entity_key TEXT NOT NULL,
        key TEXT NOT NULL,
        label TEXT NOT NULL,
        field_type TEXT NOT NULL,
        required INTEGER NOT NULL DEFAULT 0,
        pii INTEGER NOT NULL DEFAULT 0,
        enum_json TEXT NOT NULL DEFAULT '[]',
        validation_json TEXT NOT NULL DEFAULT '{}',
        searchable INTEGER NOT NULL DEFAULT 0,
        archived INTEGER NOT NULL DEFAULT 0,
        storage TEXT NOT NULL DEFAULT 'json',
        sort_order INTEGER NOT NULL DEFAULT 0,
        created_at DOUBLE PRECISION NOT NULL,
        UNIQUE(tenant_id, entity_key, key)
    )""",
    """CREATE TABLE IF NOT EXISTS meta_relations (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        source_entity TEXT NOT NULL,
        target_entity TEXT NOT NULL,
        relation_key TEXT NOT NULL,
        cardinality TEXT NOT NULL DEFAULT 'many_to_one',
        archived INTEGER NOT NULL DEFAULT 0,
        UNIQUE(tenant_id, source_entity, relation_key)
    )""",
    """CREATE TABLE IF NOT EXISTS meta_actions (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        key TEXT NOT NULL,
        label TEXT NOT NULL,
        entity_key TEXT NOT NULL,
        input_schema_json TEXT NOT NULL DEFAULT '{}',
        role_policy TEXT NOT NULL DEFAULT '',
        archived INTEGER NOT NULL DEFAULT 0,
        UNIQUE(tenant_id, key)
    )""",
    """CREATE TABLE IF NOT EXISTS meta_views (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        key TEXT NOT NULL,
        title TEXT NOT NULL,
        entity_key TEXT NOT NULL,
        columns_json TEXT NOT NULL DEFAULT '[]',
        filters_json TEXT NOT NULL DEFAULT '{}',
        sort_json TEXT NOT NULL DEFAULT '[]',
        archived INTEGER NOT NULL DEFAULT 0,
        UNIQUE(tenant_id, key)
    )""",
    """CREATE TABLE IF NOT EXISTS meta_workflows (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        key TEXT NOT NULL,
        entity_key TEXT NOT NULL,
        states_json TEXT NOT NULL DEFAULT '[]',
        transitions_json TEXT NOT NULL DEFAULT '[]',
        archived INTEGER NOT NULL DEFAULT 0,
        UNIQUE(tenant_id, key)
    )""",
    """CREATE TABLE IF NOT EXISTS document_requirements (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        key TEXT NOT NULL,
        label TEXT NOT NULL,
        category TEXT NOT NULL DEFAULT 'government',
        rule_type TEXT NOT NULL DEFAULT 'any_n_of',
        required_count INTEGER NOT NULL DEFAULT 1,
        accepted_types_json TEXT NOT NULL DEFAULT '[]',
        optional INTEGER NOT NULL DEFAULT 0,
        archived INTEGER NOT NULL DEFAULT 0,
        UNIQUE(tenant_id, key)
    )""",
    """CREATE TABLE IF NOT EXISTS policy_rules (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        role TEXT NOT NULL,
        resource TEXT NOT NULL,
        action TEXT NOT NULL,
        scope TEXT NOT NULL DEFAULT 'all',
        effect TEXT NOT NULL DEFAULT 'allow',
        conditions_json TEXT NOT NULL DEFAULT '{}',
        source_version INTEGER NOT NULL DEFAULT 1
    )""",
    """CREATE TABLE IF NOT EXISTS config_versions (
        tenant_id TEXT NOT NULL,
        version INTEGER NOT NULL,
        company_md TEXT NOT NULL DEFAULT '',
        rules_md TEXT NOT NULL DEFAULT '',
        diff_json TEXT NOT NULL DEFAULT '{}',
        actor TEXT NOT NULL,
        created_at DOUBLE PRECISION NOT NULL,
        PRIMARY KEY(tenant_id, version)
    )""",
    """CREATE TABLE IF NOT EXISTS jobs (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        payload_json TEXT NOT NULL DEFAULT '{}',
        status TEXT NOT NULL DEFAULT 'pending',
        attempts INTEGER NOT NULL DEFAULT 0,
        max_attempts INTEGER NOT NULL DEFAULT 3,
        run_after DOUBLE PRECISION NOT NULL,
        last_error TEXT NOT NULL DEFAULT '',
        idempotency_key TEXT,
        created_at DOUBLE PRECISION NOT NULL,
        updated_at DOUBLE PRECISION NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS agent_traces (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        conversation_id TEXT NOT NULL,
        messages_json TEXT NOT NULL DEFAULT '[]',
        tool_calls_json TEXT NOT NULL DEFAULT '[]',
        plan_hash TEXT NOT NULL DEFAULT '',
        created_at DOUBLE PRECISION NOT NULL
    )""",
)

CATALOG_INDEXES = (
    "CREATE INDEX IF NOT EXISTS ix_meta_fields_tenant ON meta_fields(tenant_id, entity_key, archived)",
    "CREATE INDEX IF NOT EXISTS ix_policy_rules_tenant ON policy_rules(tenant_id, role, resource)",
    "CREATE INDEX IF NOT EXISTS ix_jobs_pending ON jobs(status, run_after)",
    "CREATE INDEX IF NOT EXISTS ix_agent_traces_conv ON agent_traces(tenant_id, conversation_id, created_at)",
)


def initialize_catalog(db):
    """Create catalog and engine tables idempotently (SQLite and Postgres)."""
    for ddl in CATALOG_TABLES:
        db.execute(ddl)
    for idx in CATALOG_INDEXES:
        db.execute(idx)

    # Ensure pending_actions exists before adding columns (Postgres may not have it yet)
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS pending_actions (
            token TEXT PRIMARY KEY,
            actor_id INTEGER NOT NULL,
            action TEXT NOT NULL,
            payload TEXT NOT NULL,
            expires_at DOUBLE PRECISION NOT NULL
        )
        """
    )

    # Additive columns on pending_actions for unified proposals
    pending_cols = {
        "tenant_id": "TEXT NOT NULL DEFAULT 'default'",
        "role_snapshot": "TEXT NOT NULL DEFAULT ''",
        "plan_hash": "TEXT NOT NULL DEFAULT ''",
        "steps_json": "TEXT NOT NULL DEFAULT '[]'",
        "status": "TEXT NOT NULL DEFAULT 'pending'",
    }
    if isinstance(db, PostgresConnection):
        for col, kind in pending_cols.items():
            db.execute(f"ALTER TABLE pending_actions ADD COLUMN IF NOT EXISTS {col} {kind}")
    else:
        existing = {r["name"] for r in db.execute("PRAGMA table_info(pending_actions)")}
        for col, kind in pending_cols.items():
            if col not in existing:
                db.execute(f"ALTER TABLE pending_actions ADD COLUMN {col} {kind}")


def seed_tenant_catalog(db, tenant_id, config=None):
    """Seed catalog tables for a tenant from its configuration if not already seeded."""
    now = time.time()
    if db.execute(
        "SELECT 1 FROM meta_entities WHERE tenant_id=? AND key='employee'", (tenant_id,)
    ).fetchone():
        return

    if config is None:
        from app.services.tenant_metadata import DEFAULT_CONFIG

        row = db.execute("SELECT config FROM tenants WHERE id=?", (tenant_id,)).fetchone()
        config = json.loads(row["config"]) if row else DEFAULT_CONFIG

    for key, label, table in (
        ("employee", "Employee", "employees"),
        ("user", "Account", "users"),
        ("offer", "Offer Letter", "offer_letters"),
    ):
        db.execute(
            "INSERT INTO meta_entities(id,tenant_id,key,label,table_name,archived,created_at) VALUES(?,?,?,?,?,0,?) ON CONFLICT(tenant_id,key) DO NOTHING",
            (secrets.token_hex(12), tenant_id, key, label, table, now),
        )

    core_storage = {"name": "column", "email": "column", "phone": "column", "client": "column", "track": "column", "status": "column"}
    for idx, f in enumerate(config.get("fields", [])):
        key = f["key"]
        db.execute(
            """INSERT INTO meta_fields(id,tenant_id,entity_key,key,label,field_type,required,pii,enum_json,validation_json,searchable,archived,storage,sort_order,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,0,?,?,?) ON CONFLICT(tenant_id,entity_key,key) DO NOTHING""",
            (
                secrets.token_hex(12),
                tenant_id,
                "employee",
                key,
                f.get("label", key.title()),
                f.get("type", "text"),
                1 if f.get("required") else 0,
                1 if f.get("pii") else 0,
                json.dumps(f.get("enum", [])),
                json.dumps(f.get("validation", {})),
                1 if key in {"name", "email", "phone"} else 0,
                core_storage.get(key, "json"),
                idx,
                now,
            ),
        )

    db.execute(
        """INSERT INTO document_requirements(id,tenant_id,key,label,category,rule_type,required_count,accepted_types_json,optional,archived)
           VALUES(?,?,?,?,?,?,?,?,?,0) ON CONFLICT(tenant_id,key) DO NOTHING""",
        (
            secrets.token_hex(12),
            tenant_id,
            "government",
            "Government ID",
            "government",
            "any_n_of",
            config.get("government_minimum", 2),
            json.dumps(config.get("government_types", ["PAN_CARD", "AADHAAR_CARD"])),
            1 if config.get("government_minimum", 2) == 0 else 0,
        ),
    )
    db.execute(
        """INSERT INTO document_requirements(id,tenant_id,key,label,category,rule_type,required_count,accepted_types_json,optional,archived)
           VALUES(?,?,?,?,?,?,?,?,?,0) ON CONFLICT(tenant_id,key) DO NOTHING""",
        (
            secrets.token_hex(12),
            tenant_id,
            "bank",
            "Bank proof",
            "bank",
            "any_n_of",
            config.get("bank_minimum", 1),
            json.dumps(config.get("bank_types", ["BANK_PASSBOOK", "CHEQUE"])),
            1 if config.get("bank_minimum", 1) == 0 else 0,
        ),
    )

    db.execute(
        """INSERT INTO meta_workflows(id,tenant_id,key,entity_key,states_json,transitions_json,archived)
           VALUES(?,?,?,?,?,?,0) ON CONFLICT(tenant_id,key) DO NOTHING""",
        (
            secrets.token_hex(12),
            tenant_id,
            "onboarding",
            "employee",
            json.dumps(config.get("stages", ["draft", "submitted", "onboarded"])),
            json.dumps([
                {"from": "draft", "to": "submitted", "actor": "employee"},
                {"from": "submitted", "to": "onboarded", "actor": "hr_admin"},
                {"from": "submitted", "to": "draft", "actor": "hr_admin"},
            ]),
        ),
    )


def load_catalog(tenant_id, db=None):
    """Return active (non-archived) catalog slice for a tenant."""
    def _read(conn):
        seed_tenant_catalog(conn, tenant_id)
        entities = [dict(r) for r in conn.execute("SELECT * FROM meta_entities WHERE tenant_id=? AND archived=0", (tenant_id,))]
        fields = [dict(r) for r in conn.execute("SELECT * FROM meta_fields WHERE tenant_id=? AND archived=0 ORDER BY sort_order, key", (tenant_id,))]
        docs = [dict(r) for r in conn.execute("SELECT * FROM document_requirements WHERE tenant_id=? AND archived=0", (tenant_id,))]
        views = [dict(r) for r in conn.execute("SELECT * FROM meta_views WHERE tenant_id=? AND archived=0", (tenant_id,))]
        workflows = [dict(r) for r in conn.execute("SELECT * FROM meta_workflows WHERE tenant_id=? AND archived=0", (tenant_id,))]
        rules = [dict(r) for r in conn.execute("SELECT * FROM policy_rules WHERE tenant_id=?", (tenant_id,))]
        return {
            "entities": entities,
            "fields": fields,
            "document_requirements": docs,
            "views": views,
            "workflows": workflows,
            "policy_rules": rules,
        }

    if db is not None:
        return _read(db)
    with connection() as conn:
        return _read(conn)
