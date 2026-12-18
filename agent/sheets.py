"""Owner-scoped Excel previews and immutable revisions of the extracted import rows."""

import json
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from auth import actor, throttle
from database import files, uid, now, require, sha, log
from repository import Repository
import chat
import telemetry as obs

router = APIRouter()
EXCEL = "application/vnd.ms-excel"


class Edit(BaseModel):
    row: int = Field(ge=0, lt=2000)
    column: str = Field(min_length=1, max_length=256)
    value: str = Field(max_length=32767)


class Revision(BaseModel):
    thread_id: str
    edits: list[Edit] = Field(min_length=1, max_length=2000)


def sheet(db, c, a, key):
    f = Repository(db, c, a).blob(key)
    require(f.mime == EXCEL, "Workbook unavailable.", 404)
    return f


def attach(c, a, thread, f, edited=False):
    chat.append(
        c,
        a,
        thread,
        "user",
        ("Edited " if edited else "Attached ") + f["filename"],
        [dict(type="sheet", id=f["id"], filename=f["filename"])],
    )


@router.get("/api/sheets/{key}")
@obs.traced("sheet.preview")
def preview(req: Request, key: str):
    db = req.app.state.db
    with db.engine.connect() as c:
        a = actor(req, c)
        if key == "employees":
            repo = Repository(db, c, a)
            fields = [f["key"] for f in repo.cfg["fields"] if not f.get("archived")]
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
        return dict(id=f.id, filename=f.filename, rows=json.loads(f.text))


@router.post("/api/sheets/{key}/revisions")
@obs.traced("sheet.save")
def revise(req: Request, key: str, b: Revision):
    db = req.app.state.db
    with db.engine.begin() as c:
        a = actor(req, c)
        throttle("sheet" + a["id"])
        chat.scoped_thread(c, a, b.thread_id)
        f = sheet(db, c, a, key)
        rows = json.loads(f.text)
        for edit in b.edits:
            require(
                edit.row < len(rows) and edit.column in rows[edit.row],
                "Invalid cell.",
                422,
            )
            rows[edit.row][edit.column] = edit.value
        text = json.dumps(rows, allow_nan=False)
        require(len(text) <= 2000000, "Edited table too large.", 413)
        # Keep original bytes on the original record only. Prior approvals stay pinned.
        result = dict(id=uid(), filename=f.filename, mime=EXCEL)
        c.execute(
            files.insert().values(
                **result,
                actor=a["id"],
                tenant=a["tenant"],
                text=text,
                digest=sha(text),
                content=b"",
                created=now()
            )
        )
        attach(c, a, b.thread_id, result, True)
        log(
            c, a, "sheet.revised", dict(id=result["id"], source=key, count=len(b.edits))
        )
        return result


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
