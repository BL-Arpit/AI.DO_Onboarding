"""Serve React and all HTTP endpoints in one FastAPI process."""

import telemetry as obs


from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, BackgroundTasks, Response
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, FileResponse
from sqlalchemy.exc import IntegrityError
import os
import json
from sqlalchemy import select
from database import (
    Database,
    log,
    ROOT,
    jobs,
    audit,
    decode,
    files,
    now,
    one,
    require,
    reviews,
    rows,
    scoped,
    uid,
)
import auth, chat, sheets
import document_preview, schema_agent
from auth import actor
from accounts import deliver
from documents import stage, prepare
from operations import decide, propose
from tools import Repository, catalog


@asynccontextmanager
async def startup(app):
    url = os.getenv("DATABASE_URL")
    layout = os.getenv("DATABASE_LAYOUT", "existing")
    if layout not in ("existing", "development"):
        raise RuntimeError("Unknown DATABASE_LAYOUT")
    existing = layout == "existing"
    if not existing and url and not url.startswith("sqlite:///"):
        raise RuntimeError("Development bootstrap is restricted to SQLite.")
    if not url and existing:
        raise RuntimeError("DATABASE_URL is required for an existing workspace.")
    if existing and url and not url.startswith("sqlite:") and not auth.secure:
        raise RuntimeError("Set APP_URL to the HTTPS service origin.")
    db = Database(url or "sqlite:///development.db", existing)
    from jsonschema import Draft202012Validator
    from database import rules

    for operation in rules["operations"].values():
        Draft202012Validator.check_schema(operation["schema"])
    if os.getenv("POLICY_MODE", "shadow") not in {"shadow", "enforce"}:
        raise RuntimeError("Invalid POLICY_MODE")
    from hr_profiles import backfill
    app.state.db = db
    with db.engine.begin() as c:
        backfill(db, c)
        c.execute(
            jobs.update()
            .where(jobs.c.status == "pending", jobs.c.created < now() - 900)
            .values(status="delivery_unknown")
        )
    if not existing and os.getenv("BOOTSTRAP_EMAIL"):
        with db.engine.begin() as c:
            if not one(c, select(db.users)):
                password = os.environ["BOOTSTRAP_PASSWORD"]
                require(len(password) >= 12)
                c.execute(
                    db.users.insert().values(
                        id=uid(),
                        tenant_id="default",
                        role="super_admin",
                        name="Admin",
                        email=os.environ["BOOTSTRAP_EMAIL"].lower(),
                        password=auth.ph.hash(password),
                        must_change=1,
                    )
                )
    yield
    db.engine.dispose()


app = FastAPI(lifespan=startup, docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(auth.router)
app.include_router(chat.router)
app.include_router(sheets.router)
app.include_router(document_preview.router)
app.include_router(schema_agent.router)


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method == "POST" and request.headers.get("origin") not in (
        None,
        auth.origin,
    ):
        return JSONResponse({"detail": "Invalid origin."}, 403)
    if request.method == "POST":
        maximum = 15000000 if request.url.path == "/api/uploads" else 256000
        if (
            not request.headers.get("content-length", "").isdigit()
            or int(request.headers["content-length"]) > maximum
        ):
            return JSONResponse({"detail": "Missing or excessive request length."}, 413)
    res = await call_next(request)
    res.headers["Content-Security-Policy"] = (
        "default-src 'self'; object-src 'none'; frame-ancestors 'none'; style-src 'self' 'unsafe-inline'; base-uri 'none'; img-src 'self' data:"
    )
    if auth.secure:
        res.headers["Strict-Transport-Security"] = "max-age=31536000"
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["X-Frame-Options"] = "DENY"
    res.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        res.headers["Cache-Control"] = "no-store"
    return res


app.add_middleware(obs.RequestTrace)


@app.exception_handler(IntegrityError)
async def conflict(req, err):
    return JSONResponse({"detail": "A conflicting record already exists."}, 409)


@app.get("/api/setup")
def read_setup(req: Request):
    from company_setup import contents
    db = req.app.state.db
    with db.engine.connect() as c:
        a = actor(req,c)
        require(a["role"] in ("super_admin","owner"))
        return contents(db,c,a)


@app.post("/api/setup/preview")
def preview_setup(req: Request, b: dict):
    from first_run import prepare
    db = req.app.state.db
    with db.engine.connect() as c:
        a = actor(req, c, True)
        require(not a["must_change"])
        *_, invites, people = prepare(db, c, a, b.get("markdown"), b.get("revision"))
        return {"invites": [p["email"] for p in invites], "accounts": len(people)}


@app.post("/api/setup")
@obs.traced("workspace.setup")
def setup(req: Request, b: dict, background: BackgroundTasks):
    import first_run
    db = req.app.state.db
    with db.engine.begin() as c:
        a = actor(req, c, True)
        require(not a["must_change"], "Change your temporary password first.")
        require(b.get("confirm") is True, "Confirm company setup.", 422)
        batch = first_run.create(db, c, a, b.get("markdown"), b.get("revision"))
    if batch:
        background.add_task(deliver, db, batch)
    return {"queued": len(batch)}


@app.get("/api/config/history")
@obs.traced("config.history")
def revisions(req: Request):
    db = req.app.state.db
    with db.engine.connect() as c:
        a = actor(req, c)
        require(a["role"] in ("super_admin", "owner"))
        return rows(
            c,
            select(audit.c.id, audit.c.created)
            .where(audit.c.tenant == a["tenant"], audit.c.event == "config.snapshot")
            .order_by(audit.c.created.desc()),
        )


@app.get("/api/proposals/pending")
@obs.traced("review.pending")
def pending(req: Request):
    with req.app.state.db.engine.connect() as c:
        a = actor(req, c)
        return [
            dict(
                id=r["id"],
                operation=decode(r["payload"])["name"],
                input=decode(r["payload"])["input"],
            )
            for r in rows(
                c,
                select(reviews).where(
                    scoped(reviews, a),
                    reviews.c.status == "pending",
                    reviews.c.expires > now(),
                ),
            )
        ]


@app.get("/health")
def health():
    return {"ready": True}


@app.get("/api/schema")
@obs.traced("catalog.read")
def schema(req: Request):
    db = req.app.state.db
    with db.engine.connect() as c:
        preload = {}
        user = actor(req, c, preload=preload)
        return catalog(Repository(db, c, user, preload=preload))


@app.post("/api/uploads")
@obs.traced("upload.receive")
def upload(req: Request, b: dict):
    db = req.app.state.db
    with db.engine.connect() as c:
        a = actor(req, c)
        auth.throttle("uploads" + a["id"])
        if b.get("thread_id"):
            chat.scoped_thread(c, a, b["thread_id"])
    prepared = prepare(b)
    with db.engine.begin() as c:
        current = actor(req, c)
        require((current["id"], current["tenant"]) == (a["id"], a["tenant"]))
        if b.get("thread_id"):
            chat.scoped_thread(c, current, b["thread_id"])
        result = stage(c, current, prepared)
        if b.get("thread_id"):
            if result["mime"] == sheets.EXCEL:
                sheets.attach(c, a, b["thread_id"], result)
                if any(
                    row.get("access") == "Google Workspace"
                    for row in json.loads(prepared[3])
                ):
                    review = propose(
                        db,
                        c,
                        current,
                        "employee.bulk_create",
                        {"blob_id": result["id"]},
                    )
                    chat.append(
                        c,
                        current,
                        b["thread_id"],
                        "assistant",
                        "Review existing employee access. Confirm to activate accounts and email sign-in links.",
                        [review["ui"]],
                    )
            else:
                chat.append(
                    c, a, b["thread_id"], "user", "Attached " + result["filename"]
                )
        return result


@app.get("/api/files/{key}")
@obs.traced("file.download")
def download(req: Request, key: str):
    db = req.app.state.db
    with db.engine.begin() as c:
        a = actor(req, c)
        repo = Repository(db, c, a)
        f = one(
            c, select(files).where(files.c.tenant == a["tenant"], files.c.id == key)
        )
        require(f, "File unavailable.", 404)
        # Only application-generated offer artifacts are eligible for download.
        require(
            repo.offer_for_file(key),
            "Uploads are private and cannot be downloaded.",
            403,
        )
        log(c, a, "offer.download", {"id": key})
        return Response(
            f.content, media_type=f.mime, headers={"Content-Disposition": "attachment"}
        )


@app.post("/api/proposals")
@obs.traced("review.request")
def proposal(req: Request, b: dict):
    db = req.app.state.db
    with db.engine.begin() as c:
        a = actor(req, c)
        require(
            isinstance(b.get("operation"), str) and isinstance(b.get("input"), dict),
            "Expected operation and input.",
            422,
        )
        return propose(db, c, a, b["operation"], b["input"])


@app.post("/api/actions/{key}/{verb}")
@obs.traced("review.transaction")
def review(req: Request, key: str, verb: str, background: BackgroundTasks):
    db = req.app.state.db
    with db.engine.begin() as c:
        result, batch = decide(db, c, actor(req, c), key, verb)
    if batch:
        background.add_task(deliver, db, batch)
    return result


dist = ROOT / "frontend/dist"


@app.get("/")
@app.get("/login")
def index():
    return FileResponse(dist / "index.html")


app.mount(
    "/assets", StaticFiles(directory=dist / "assets", check_dir=False), name="assets"
)
