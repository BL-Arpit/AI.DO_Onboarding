"""Additive SQLite/PostgreSQL schema; model output is never migration input."""

import json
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


def initialize():
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        for name, columns in TABLES.items():
            db.execute(f"CREATE TABLE IF NOT EXISTS {name} ({columns})")
        additions = {
            "tenant_id": "TEXT",
            "role_snapshot": "TEXT",
            "plan_hash": "TEXT",
            "status": "TEXT NOT NULL DEFAULT 'pending'",
            "result": "TEXT",
            "policy_version": "INTEGER",
            "bulk_ack": "INTEGER NOT NULL DEFAULT 0",
        }
        existing = (
            set()
            if isinstance(db, PostgresConnection)
            else {r["name"] for r in db.execute("PRAGMA table_info(pending_actions)")}
        )
        for name, definition in additions.items():
            if isinstance(db, PostgresConnection):
                db.execute(
                    f"ALTER TABLE pending_actions ADD COLUMN IF NOT EXISTS {name} {definition}"
                )
            elif name not in existing:
                db.execute(f"ALTER TABLE pending_actions ADD COLUMN {name} {definition}")
        db.execute(
            "CREATE INDEX IF NOT EXISTS engine_policy_lookup ON policy_rules(tenant_id,role,resource,action)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS engine_jobs_ready ON jobs(status,available,lease_until)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS engine_records_lookup ON meta_records(tenant_id,entity,archived)"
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
