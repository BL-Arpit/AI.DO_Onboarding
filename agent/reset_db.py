"""One-shot, transaction-scoped reset for the existing super admin's workspace."""

import os
import re
import sqlalchemy as sa
from aido.storage.database import connect, now

CONFIRM = "PURGE_KEEP_SUPER_ADMIN"
ledger = sa.Table(
    "aido_py_reset_runs",
    sa.MetaData(),
    sa.Column("id", sa.String, primary_key=True),
    sa.Column("tenant", sa.String, nullable=False),
    sa.Column("created", sa.BigInteger, nullable=False),
)


def reset(conn, *, preview=False):
    """Preview or execute the explicitly guarded reset while preserving the configured administrator."""
    if not preview and os.getenv("AIDO_RESET_CONFIRM") != CONFIRM:
        return
    run = os.getenv("AIDO_RESET_ID", "")
    if not preview:
        if not re.fullmatch(r"reset-[0-9a-f]{32}", run):
            raise RuntimeError(
                "Use a fresh reset- followed by 32 lowercase hex digits."
            )
        # The host may already own a reset table with different required columns.
        if sa.inspect(conn).has_table("aido_reset_runs"):
            legacy = sa.Table(
                "aido_reset_runs", sa.MetaData(), autoload_with=conn, resolve_fks=False
            )
            if "id" not in legacy.c:
                raise RuntimeError("Cannot verify previous reset IDs. Reset stopped.")
            if conn.scalar(sa.select(legacy.c.id).where(legacy.c.id == run)):
                print("Reset already recorded by the previous version. Skipping.")
                return
        ledger.create(conn, checkfirst=True)
        if conn.scalar(sa.select(ledger.c.id).where(ledger.c.id == run)):
            print("Reset already completed. Skipping.")
            return
    email = os.getenv("SUPER_ADMIN_EMAIL", "").strip().lower()
    if not email or "@" not in email:
        raise RuntimeError("SUPER_ADMIN_EMAIL required.")
    meta = sa.MetaData()
    names = set(sa.inspect(conn).get_table_names())

    def table(name):
        """Reflect a reset target without following unrelated foreign keys."""
        return sa.Table(name, meta, autoload_with=conn, resolve_fks=False)

    users = table("users")
    scope = users.c.tenant_id if "tenant_id" in users.c else users.c.tenant
    admins = conn.execute(
        sa.select(
            users.c.id, scope.label("workspace"), users.c.role, users.c.disabled
        ).where(sa.func.lower(users.c.email) == email)
    ).all()
    if (
        len(admins) != 1
        or admins[0].role != "super_admin"
        or admins[0].disabled
        or not admins[0].workspace
    ):
        raise RuntimeError(
            "Expected one enabled SUPER_ADMIN_EMAIL with super_admin role. No reset."
        )
    keep, tenant = admins[0].id, admins[0].workspace
    ids = sa.select(users.c.id).where(scope == tenant)
    others = ids.where(users.c.id != keep)
    print("Workspace", tenant, "preview" if preview else "one-time reset")

    def remove(name, column, match):
        """Apply the scoped reset predicate to an existing table and column."""
        if name not in names:
            return
        t = table(name)
        condition = (
            t.c[column].in_(match)
            if isinstance(match, sa.sql.Select)
            else t.c[column] == match
        )
        apply_filter(name, t, condition)

    def apply_filter(name, t, condition):
        """Count matching rows in preview mode or delete them during an authorized reset."""
        if preview:
            count = conn.scalar(
                sa.select(sa.func.count()).select_from(t).where(condition)
            )
        else:
            count = conn.execute(t.delete().where(condition)).rowcount
        if count:
            print(name, count)

    # Resolve legacy ownership before recording the run or deleting any data.
    legacy_filters = {}
    for name in ("aido_agent_messages", "chat_messages", "pending_actions",
                 "document_previews", "imports", "chat_conversations"):
        if name not in names:
            continue
        t = table(name)
        tenant_keys = [k for k in ("tenant_id", "tenant") if k in t.c]
        if tenant_keys:
            legacy_filters[name] = sa.and_(*(t.c[k] == tenant for k in tenant_keys))
        elif "user_id" in t.c:
            legacy_filters[name] = t.c.user_id.in_(ids)
        else:
            # Use only a declared, unambiguous relationship to users.id.
            keys = [fk["constrained_columns"][0] for fk in sa.inspect(conn).get_foreign_keys(name)
                    if fk["referred_table"] == "users" and fk["referred_columns"] == ["id"]
                    and fk.get("referred_schema") in (None, sa.inspect(conn).default_schema_name)
                    and fk["constrained_columns"] == ["owner_id"]]
            if len(keys) == 1:
                legacy_filters[name] = t.c[keys[0]].in_(ids)
            elif conn.scalar(sa.select(sa.literal(1)).select_from(t).limit(1)):
                raise RuntimeError(f"Reset stopped: cannot identify workspace for {name}. "
                                   f"Column names: {', '.join(t.c.keys())}")

    if not preview:
        conn.execute(ledger.insert().values(id=run, tenant=tenant, created=now()))
    for name, condition in legacy_filters.items():
        apply_filter(name, table(name), condition)
    for key in (
        "messages",
        "threads",
        "reviews",
        "jobs",
        "files",
        "records",
        "sessions",
        "audit",
    ):
        remove("aido_py_" + key, "tenant", tenant)
    # Drop only the generated tables registered by this company's approved setup.
    if "aido_py_settings" in names:
        from aido.company.company_tables import prefix, identifier, ordered
        from aido.storage.database import decode

        saved = table("aido_py_settings")
        cfg = decode(
            conn.scalar(sa.select(saved.c.payload).where(saved.c.id == tenant))
        )
        if "employee_columns" in cfg:
            for key in reversed(ordered(cfg.get("service_tables", {}))):
                name = prefix(tenant) + identifier(key)
                if name not in names:
                    continue
                generated = table(name)
                if "record_id" not in generated.primary_key.columns:
                    raise RuntimeError("Unexpected company table. Reset stopped.")
                print("Company table", name)
                if not preview:
                    generated.drop(conn)
    remove("aido_py_settings", "id", tenant)
    # Clear the previous profile the repository would otherwise read as fallback.
    remove("aido_agent_company_settings", "id", tenant)
    remove("company_config_md_versions", "tenant_id", tenant)
    if "offer_letters" in names:
        offers = table("offer_letters")
        remove(
            "offer_files",
            "offer_id",
            sa.select(offers.c.id).where(offers.c.tenant_id == tenant),
        )
    if "user_invitations" in names:
        invites = table("user_invitations")
        remove(
            "invitation_claims",
            "invitation_id",
            sa.select(invites.c.id).where(invites.c.tenant_id == tenant),
        )
    for name in (
        "offer_upload_staging",
        "offer_letters",
        "user_invitations",
        "sheet_artifacts",
        "employee_requests",
        "feature_confirmations",
        "workflow_tasks",
        "workflow_instances",
        "org_positions",
        "agent_step_results",
        "agent_traces",
        "jobs",
        "engine_attachments",
        "engine_audit",
        "domain_events",
        "record_history",
        "meta_records",
        "personal_views",
    ):
        remove(name, "tenant_id", tenant)
    if "employees" in names:
        people = table("employees")
        person_ids = sa.select(people.c.id).where(people.c.tenant_id == tenant)
        if "documents" in names:
            docs = table("documents")
            remove(
                "document_uploads",
                "doc_id",
                sa.select(docs.c.id).where(docs.c.employee_id.in_(person_ids)),
            )
            remove("documents", "employee_id", person_ids)
        remove("audit", "employee_id", person_ids)
    remove("audit", "actor", ids)
    remove("employees", "tenant_id", tenant)
    remove("auth_sessions", "user_id", ids)
    remove("user_identities", "user_id", others)
    remove("aido_py_identities", "id", others)
    remove("users", "id", others)
    remaining = conn.scalars(ids).all()
    if not preview and remaining != [keep]:
        raise RuntimeError("Reset verification failed.")
    if preview:
        print("Preview only. No writes.")


if __name__ == "__main__":
    with connect(os.environ["DATABASE_URL"]).connect() as conn:
        reset(conn, preview=True)
