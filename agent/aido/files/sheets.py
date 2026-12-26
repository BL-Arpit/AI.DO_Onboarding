"""Read-only previews for private uploads and authorized employee records."""

import json
from fastapi import APIRouter, Request
from aido.identity.auth import actor
from aido.storage.database import require, log
from aido.storage.repository import Repository
from aido.conversation import chat
from aido.observability import telemetry as obs

router = APIRouter(tags=["Sheets"])
EXCEL = "application/vnd.ms-excel"


def sheet(db, c, a, key):
    """Verify that the requesting actor owns a supported workbook."""
    f = Repository(db, c, a).blob(key)
    require(f.mime == EXCEL, "Workbook unavailable.", 404)
    return f


def attach(c, a, thread, f):
    """Append a preview reference to the thread without copying workbook rows into chat."""
    chat.append(
        c,
        a,
        thread,
        "user",
        "Attached " + f["filename"],
        [dict(type="sheet", id=f["id"], filename=f["filename"])],
    )


@router.get("/api/sheets/{key}")
@obs.traced("sheet.preview")
def preview(req: Request, key: str):
    """Return permitted employee columns or the uploader's extracted workbook rows."""
    db = req.app.state.db
    with db.engine.begin() as c:
        a = actor(req, c)
        if key == "employees":
            repo = Repository(db, c, a)
            fields = [f["key"] for f in repo.cfg["fields"] if not f.get("archived")
                      and f["key"] not in {"id", "user_id", "tenant_id", "record_id", "version"}]
            columns = list(dict.fromkeys([*fields, "status"]))
            return dict(
                filename="Employees",
                columns=columns,
                rows=[
                    {k: row.get(k) for k in columns}
                    for row in repo.query("employees", limit=float("inf"))
                ],
            )
        f = sheet(db, c, a, key)
        log(c, a, "sheet.preview", {"id": key})
        return dict(id=f.id, filename=f.filename, rows=json.loads(f.text))


def summary(rows, fields):
    """Check every row locally. Give the model bounded findings without the workbook."""
    required = [f["key"] for f in fields if f.get("required")]
    seen = set()
    problems = []
    for index, row in enumerate(rows, 1):
        missing = [
            k
            for k in required
            if not str(row.get(k) if row.get(k) is not None else "").strip()
        ]
        email = str(row.get("email") or "").strip().casefold()
        duplicate = bool(email and email in seen)
        if missing or duplicate:
            problems.append(dict(row=index, missing=missing, duplicate_email=duplicate))
        if email:
            seen.add(email)
    return dict(
        checked=len(rows),
        issue_rows=len(problems),
        examples=problems[:12],
        import_limit=100,
    )
