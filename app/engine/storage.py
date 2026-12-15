"""Additive SQLite/PostgreSQL schema; model output is never migration input."""

import json
import logging
import time

from app.repositories.database import PostgresConnection, connection

TABLES = {
    "meta_entities": "tenant_id TEXT, id TEXT, spec TEXT NOT NULL, PRIMARY KEY(tenant_id,id)",
    "meta_fields": "tenant_id TEXT, entity TEXT, id TEXT, spec TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(tenant_id,entity,id)",
    "meta_relations": "tenant_id TEXT, id TEXT, spec TEXT NOT NULL, PRIMARY KEY(tenant_id,id)",
    "meta_actions": "tenant_id TEXT, id TEXT, spec TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(tenant_id,id)",
    "meta_views": "tenant_id TEXT, id TEXT, spec TEXT NOT NULL, PRIMARY KEY(tenant_id,id)",
    "meta_workflows": "tenant_id TEXT, id TEXT, spec TEXT NOT NULL, PRIMARY KEY(tenant_id,id)",
    "document_requirements": "tenant_id TEXT, id TEXT, spec TEXT NOT NULL, PRIMARY KEY(tenant_id,id)",
    "policy_rules": "tenant_id TEXT, id TEXT, role TEXT NOT NULL, resource TEXT NOT NULL, action TEXT NOT NULL, spec TEXT NOT NULL, PRIMARY KEY(tenant_id,id)",
    "config_versions": "tenant_id TEXT, version INTEGER, company_md TEXT NOT NULL, rules_md TEXT NOT NULL, compiled TEXT NOT NULL, actor TEXT NOT NULL, created DOUBLE PRECISION NOT NULL, PRIMARY KEY(tenant_id,version)",
    "meta_records": "tenant_id TEXT, entity TEXT, id TEXT, data TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, archived INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(tenant_id,entity,id)",
    "record_history": "tenant_id TEXT, entity TEXT, id TEXT, record_id TEXT NOT NULL, valid_from DOUBLE PRECISION NOT NULL, valid_to DOUBLE PRECISION, data TEXT NOT NULL, actor TEXT NOT NULL, PRIMARY KEY(tenant_id,id)",
    "org_positions": "tenant_id TEXT, employee_id TEXT, manager_id TEXT, department TEXT, location TEXT, designation TEXT, grade TEXT, PRIMARY KEY(tenant_id,employee_id)",
    "workflow_instances": "tenant_id TEXT, id TEXT, workflow_id TEXT NOT NULL, record_id TEXT NOT NULL, state TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(tenant_id,id)",
    "workflow_tasks": "tenant_id TEXT, id TEXT, instance_id TEXT NOT NULL, owner TEXT NOT NULL, state TEXT NOT NULL, due DOUBLE PRECISION, spec TEXT NOT NULL, PRIMARY KEY(tenant_id,id)",
    "domain_events": "tenant_id TEXT, id TEXT, kind TEXT NOT NULL, payload TEXT NOT NULL, created DOUBLE PRECISION NOT NULL, PRIMARY KEY(tenant_id,id)",
    "jobs": "id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL, idem TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0, available DOUBLE PRECISION NOT NULL, lease_until DOUBLE PRECISION NOT NULL DEFAULT 0, lease_owner TEXT, result TEXT, UNIQUE(tenant_id,idem)",
    "agent_traces": "id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, actor TEXT NOT NULL, thread_id TEXT NOT NULL, trace TEXT NOT NULL, created DOUBLE PRECISION NOT NULL",
    "agent_step_results": "tenant_id TEXT, plan_id TEXT, step INTEGER, result TEXT NOT NULL, PRIMARY KEY(tenant_id,plan_id,step)",
    "engine_audit": "id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, resource TEXT NOT NULL, details TEXT NOT NULL, created DOUBLE PRECISION NOT NULL",
    "engine_attachments": "id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, record_id TEXT NOT NULL, uploaded_by TEXT NOT NULL, mime TEXT NOT NULL, sha256 TEXT NOT NULL, filename TEXT NOT NULL, content TEXT NOT NULL, created DOUBLE PRECISION NOT NULL",
    "personal_views": "tenant_id TEXT, actor TEXT, id TEXT, spec TEXT NOT NULL, PRIMARY KEY(tenant_id,actor,id)",
}


# These signatures belong to the previous Antigravity engine. They are not
# interchangeable with this engine merely because their table names match.
LEGACY_MARKERS = {
    "meta_entities": {"table_name", "key"},
    "meta_fields": {"entity_key", "field_type"},
    "meta_relations": {"source_entity", "relation_key"},
    "meta_actions": {"input_schema_json", "entity_key"},
    "meta_views": {"columns_json", "entity_key"},
    "meta_workflows": {"states_json", "transitions_json"},
    "document_requirements": {"accepted_types_json", "required_count"},
    "policy_rules": {"conditions_json", "source_version"},
    "config_versions": {"diff_json", "created_at"},
    "jobs": {"payload_json", "run_after"},
    "agent_traces": {"messages_json", "tool_calls_json"},
    "pending_actions": {"token", "actor_id", "expires_at"},
}
PENDING_BASE = (
    "id TEXT PRIMARY KEY,user_id TEXT NOT NULL,conversation_id TEXT NOT NULL,"
    "operation TEXT NOT NULL,payload TEXT NOT NULL,expires DOUBLE PRECISION NOT NULL,"
    "used INTEGER NOT NULL DEFAULT 0"
)


def columns(db, table):
    """Inspect the current schema without probing a missing PostgreSQL relation."""
    if not table.isidentifier():
        raise ValueError("Invalid internal table name")
    if isinstance(db, PostgresConnection):
        return {
            r["column_name"]
            for r in db.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema=current_schema() AND table_name=?",
                (table,),
            )
        }
    return {r["name"] for r in db.execute(f'PRAGMA table_info("{table}")')}


def _archive_legacy(db):
    db.execute(
        "CREATE TABLE IF NOT EXISTS agent_schema_migrations ("
        "source_table TEXT NOT NULL,archive_table TEXT PRIMARY KEY,"
        "source_columns TEXT NOT NULL,row_count INTEGER NOT NULL,created DOUBLE PRECISION NOT NULL)"
    )
    for table, markers in LEGACY_MARKERS.items():
        existing = columns(db, table)
        if not markers <= existing:
            continue
        base = "aido_legacy_v2_" + table
        archive, number = base, 1
        while columns(db, archive):
            archive = base + "_" + str(number)
            number += 1
        count = db.execute(f'SELECT count(*) AS n FROM "{table}"').fetchone()["n"]
        db.execute(f'ALTER TABLE "{table}" RENAME TO "{archive}"')
        db.execute(
            "INSERT INTO agent_schema_migrations VALUES(?,?,?,?,?)",
            (table, archive, json.dumps(sorted(existing)), count, time.time()),
        )
        logging.getLogger(__name__).warning(
            "Preserved incompatible Agent V2 table %s as %s (%d rows). "
            "Legacy configuration and queued work are retained, not replayed automatically.",
            table,
            archive,
            count,
        )


def _add_columns(db, table, additions):
    existing = columns(db, table)
    for name, definition in additions.items():
        if name not in existing:
            clause = " IF NOT EXISTS" if isinstance(db, PostgresConnection) else ""
            db.execute(f'ALTER TABLE "{table}" ADD COLUMN{clause} "{name}" {definition}')


def _required_columns(definition):
    # Declarations are repository constants, never model/Markdown SQL.
    return {
        tokens[0]
        for part in definition.split(",")
        if len(tokens := part.strip().split()) >= 2 and tokens[1] in {"TEXT", "INTEGER", "DOUBLE"}
    }


def initialize():
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        # Preserve old schemas before CREATE IF NOT EXISTS can silently keep them.
        # The complete operation is transactional, including table renames.
        _archive_legacy(db)
        for name, definition in TABLES.items():
            db.execute(f"CREATE TABLE IF NOT EXISTS {name} ({definition})")
        db.execute(f"CREATE TABLE IF NOT EXISTS pending_actions ({PENDING_BASE})")
        _add_columns(
            db,
            "pending_actions",
            {
                "used": "INTEGER NOT NULL DEFAULT 0",
                "tenant_id": "TEXT",
                "role_snapshot": "TEXT",
                "plan_hash": "TEXT",
                "status": "TEXT NOT NULL DEFAULT 'pending'",
                "result": "TEXT",
                "policy_version": "INTEGER",
                "bulk_ack": "INTEGER NOT NULL DEFAULT 0",
            },
        )
        # Also support earlier versions of our own queue that lack lease fields.
        _add_columns(
            db,
            "jobs",
            {
                "status": "TEXT NOT NULL DEFAULT 'pending'",
                "attempts": "INTEGER NOT NULL DEFAULT 0",
                "available": "DOUBLE PRECISION NOT NULL DEFAULT 0",
                "lease_until": "DOUBLE PRECISION NOT NULL DEFAULT 0",
                "lease_owner": "TEXT",
                "result": "TEXT",
            },
        )
        for name, definition in {**TABLES, "pending_actions": PENDING_BASE}.items():
            missing = _required_columns(definition) - columns(db, name)
            if missing:
                raise RuntimeError(
                    f"Unrecognized Agent V2 schema for {name}; missing columns: "
                    + ", ".join(sorted(missing))
                    + ". Migration rolled back; existing data was not removed."
                )
        # Distinct names avoid an old renamed table's indexes hiding current ones.
        db.execute(
            "CREATE INDEX IF NOT EXISTS aido_v2_policy_lookup ON policy_rules(tenant_id,role,resource,action)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS aido_v2_jobs_ready ON jobs(status,available,lease_until)"
        )
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS aido_v2_jobs_idem ON jobs(tenant_id,idem)")
        db.execute(
            "CREATE INDEX IF NOT EXISTS aido_v2_records_lookup ON meta_records(tenant_id,entity,archived)"
        )


def encode(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def audit(db, actor, action, resource, details):
    import secrets

    db.execute(
        "INSERT INTO engine_audit VALUES(?,?,?,?,?,?,?)",
        (
            secrets.token_hex(16),
            actor["tenant_id"],
            actor["id"],
            action,
            resource,
            encode(details),
            time.time(),
        ),
    )


def version(db, tenant):
    row = db.execute(
        "SELECT MAX(version) AS version FROM config_versions WHERE tenant_id=?", (tenant,)
    ).fetchone()
    return row["version"] or 0


def table_specs(db, table, tenant):
    if table not in TABLES or table not in {
        "meta_entities",
        "meta_fields",
        "meta_actions",
        "meta_views",
        "meta_workflows",
        "document_requirements",
    }:
        raise ValueError("Not a catalog table")
    return [
        json.loads(row["spec"])
        for row in db.execute(f"SELECT spec FROM {table} WHERE tenant_id=?", (tenant,))
    ]
