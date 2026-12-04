"""Read-only derived artifacts; no client-supplied rows or arbitrary SQL."""

import json
import math
import secrets
import time

from fastapi import HTTPException
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

from app.repositories.database import audit, connection
from app.security.policy import authorize_account, authorize_feature
from app.services.excel import cell_text
from app.services.tenant_metadata import configuration

MAX_ROWS = 50000
MAX_BYTES = 8 * 1024 * 1024
EMPLOYEE_COLUMNS = [
    {"key": k, "label": label, "type": "text"}
    for k, label in [
        ("name", "Name"),
        ("email", "Email"),
        ("phone", "Phone"),
        ("client", "Client"),
        ("track", "Track"),
        ("status", "Onboarding status"),
        ("employment_status", "Employment status"),
    ]
]
ACCOUNT_COLUMNS = [
    {"key": k, "label": label, "type": "text"}
    for k, label in [
        ("name", "Name"),
        ("email", "Email"),
        ("role", "Role"),
        ("disabled", "Disabled"),
    ]
]


def clean(value):
    return ILLEGAL_CHARACTERS_RE.sub("", cell_text(value))


def create(actor, source="employees", ids=None, title="Employee list"):
    authorize_feature(actor, "sheets.create")
    if source not in ("employees", "accounts"):
        raise HTTPException(422, "Unsupported sheet source.")
    if source == "employees" and actor["role"] not in ("owner", "hr_admin"):
        raise HTTPException(403, "Employee lists are unavailable for your role.")
    if ids is not None and len(ids) > MAX_ROWS:
        raise HTTPException(413, "Sheet exceeds 50,000 rows.")
    wanted = set(ids) if ids is not None else None
    columns = list(EMPLOYEE_COLUMNS if source == "employees" else ACCOUNT_COLUMNS)
    if source == "employees":
        for field in configuration(actor["tenant_id"])["fields"]:
            if field["key"] not in {c["key"] for c in columns}:
                columns.append(
                    {"key": field["key"], "label": field["label"], "type": field["type"]}
                )
    rows = []
    size = 0
    with connection() as db:
        # Same tenant/soft-delete predicate and staff/account policy as the live directory.
        if source == "employees":
            query = "SELECT id,user_id,tenant_id,name,email,phone,client,track,status,employment_status,metadata FROM employees WHERE tenant_id=? AND deleted_at IS NULL LIMIT 50001"
        else:
            query = "SELECT id,name,email,role,tenant_id,must_change,disabled FROM users WHERE tenant_id=? LIMIT 50001"
        for record in db.execute(query, (actor["tenant_id"],)):
            row = dict(record)
            if wanted is not None and row["id"] not in wanted:
                continue
            if source == "accounts":
                try:
                    authorize_account(actor, row, write=True)
                except HTTPException:
                    continue
            values = {
                **(json.loads(row.get("metadata", "{}"))),
                **{k: v for k, v in row.items() if k != "metadata"},
            }
            visible = {c["key"]: clean(values.get(c["key"], "")) for c in columns}
            entry = {"target_id": row["id"], "values": visible}
            size += len(json.dumps(entry, ensure_ascii=False).encode())
            if size > MAX_BYTES or len(rows) >= MAX_ROWS:
                raise HTTPException(413, "Sheet exceeds the row or size limit.")
            rows.append(entry)
        identifier = secrets.token_hex(16)
        now = time.time()
        roles = (
            ["owner", "hr_admin"] if source == "employees" else ["super_admin", "owner", "hr_admin"]
        )
        db.execute(
            "INSERT INTO sheet_artifacts(id,tenant_id,created_by,role_scope,title,source,columns_json,rows_json,created_at,expires_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                identifier,
                actor["tenant_id"],
                actor["id"],
                json.dumps(roles),
                title,
                source,
                json.dumps(columns),
                json.dumps(rows, ensure_ascii=False),
                now,
                now + 24 * 3600,
            ),
        )
        audit(db, None, actor["id"], "sheet_created", source)
    return {
        "id": identifier,
        "title": title,
        "url": "/sheets/" + identifier,
        "rows": len(rows),
        "expires_at": now + 24 * 3600,
    }


def for_chat(actor, data):
    if not isinstance(data, dict):
        return None
    kind = data.get("type")
    if kind == "employees":
        return create(actor, ids=[p["id"] for p in data.get("employees", [])])
    if kind == "hr_admins":
        return create(
            actor, source="accounts", ids=[p["id"] for p in data.get("admins", [])], title="HR team"
        )
    if kind == "accounts":
        return create(
            actor,
            source="accounts",
            ids=[p["id"] for p in data.get("accounts", [])],
            title="Company accounts",
        )
    return None


def read(
    actor,
    identifier,
    action="sheets.read",
    search="",
    sort=None,
    direction="asc",
    filter_column=None,
    filter_value="",
):
    authorize_feature(actor, action)
    with connection() as db:
        row = db.execute(
            "SELECT * FROM sheet_artifacts WHERE id=? AND tenant_id=?",
            (identifier, actor["tenant_id"]),
        ).fetchone()
        if (
            not row
            or row["expires_at"] <= time.time()
            or actor["role"] not in json.loads(row["role_scope"])
        ):
            raise HTTPException(404, "Sheet unavailable.")
        columns = json.loads(row["columns_json"])
        keys = {c["key"] for c in columns}
        if (sort and sort not in keys) or (filter_column and filter_column not in keys):
            raise HTTPException(422, "Unknown sheet column.")
        if row["source"] == "employees":
            allowed = {
                r["id"]
                for r in db.execute(
                    "SELECT id FROM employees WHERE tenant_id=? AND deleted_at IS NULL",
                    (actor["tenant_id"],),
                )
            }
        else:
            allowed = set()
            for account in db.execute(
                "SELECT id,role,tenant_id FROM users WHERE tenant_id=?", (actor["tenant_id"],)
            ):
                try:
                    authorize_account(actor, dict(account), write=True)
                except HTTPException:
                    continue
                allowed.add(account["id"])
        values = [
            entry["values"]
            for entry in json.loads(row["rows_json"])
            if entry["target_id"] in allowed
        ]
    if search:
        values = [r for r in values if search.casefold() in " ".join(r.values()).casefold()]
    if filter_column:
        values = [r for r in values if filter_value.casefold() in r[filter_column].casefold()]
    if sort:
        kind = next(c["type"] for c in columns if c["key"] == sort)

        def key(r):
            value = r[sort]
            if kind == "number":
                try:
                    numeric = float(value)
                    return (1, numeric) if math.isfinite(numeric) else (0, 0)
                except ValueError:
                    return (0, 0)
            return value.casefold()

        values.sort(key=key, reverse=direction == "desc")
    return {
        "id": identifier,
        "title": row["title"],
        "columns": columns,
        "rows": values,
        "total": len(values),
        "expires_at": row["expires_at"],
    }
