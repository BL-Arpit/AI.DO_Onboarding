"""Serve React and all HTTP endpoints in one FastAPI process."""

import telemetry as obs


from contextlib import asynccontextmanager
from pydantic import BaseModel, Field, StrictBool
from fastapi.exceptions import RequestValidationError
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
    """Validate runtime settings, initialize workspace resources and dispose the engine on shutdown."""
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
    app.state.conversation_cache = chat.HistoryCache()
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


app = FastAPI(title="AIDO", lifespan=startup, docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(auth.router)
app.include_router(chat.router)
app.include_router(sheets.router)
app.include_router(document_preview.router)
app.include_router(schema_agent.router)


@app.middleware("http")
async def protect(request: Request, call_next):
    """Check request origin and size before adding response security headers."""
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
    """Return a conflict response without exposing database internals."""
    return JSONResponse({"detail": "A conflicting record already exists."}, 409)


@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    """Never echo passwords, base64 files or other raw request data in errors."""
    error = exc.errors()[0]
    field = ".".join(str(part) for part in error["loc"])
    return JSONResponse({"detail": f"Check {field}. {error['msg']}"}, 422)


class SetupPreview(BaseModel):
    markdown: str = Field(max_length=16000, description="Completed five-section setup form")
    revision: int | None = None


class SetupApproval(SetupPreview):
    confirm: StrictBool = False


class FileUpload(BaseModel):
    filename: str
    base64: str = Field(repr=False, description="Base64 content without a data URL prefix")
    thread_id: str | None = None


class ProposalRequest(BaseModel):
    operation: str = Field(examples=["employee.create"])
    input: dict = Field(examples=[{"values": {"name": "Example", "email": "example@example.org", "phone": "9876543210"}}])


@app.get("/api/setup", tags=["Company"])
def read_setup(req: Request):
    """Reconstruct the editable setup form and revision for an authorized administrator."""
    from company_setup import contents
    db = req.app.state.db
    with db.engine.connect() as c:
        a = actor(req,c)
        require(a["role"] in ("super_admin","owner"))
        return contents(db,c,a)


@app.post("/api/setup/preview", tags=["Company"])
def preview_setup(req: Request, draft: SetupPreview):
    """Validate company settings and list new invitees without provisioning."""
    from first_run import prepare
    db = req.app.state.db
    with db.engine.connect() as c:
        a = actor(req, c, True)
        require(not a["must_change"])
        *_, invites, people = prepare(db, c, a, draft.markdown, draft.revision)
        return {"invites": [p["email"] for p in invites], "accounts": len(people)}


@app.post("/api/setup", tags=["Company"])
@obs.traced("workspace.setup")
def setup(req: Request, draft: SetupApproval, background: BackgroundTasks):
    """Commit the approved configuration and schedule invitations after commit."""
    import first_run
    db = req.app.state.db
    with db.engine.begin() as c:
        a = actor(req, c, True)
        require(not a["must_change"], "Change your temporary password first.")
        require(draft.confirm, "Confirm company setup.", 422)
        batch = first_run.create(db, c, a, draft.markdown, draft.revision)
    if batch:
        background.add_task(deliver, db, batch)
    return {"queued": len(batch)}


@app.get("/api/config/history", tags=["Company"])
@obs.traced("config.history")
def revisions(req: Request):
    """List configuration snapshots for the current workspace."""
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


@app.get("/api/proposals/pending", tags=["Approvals"])
@obs.traced("review.pending")
def pending(req: Request):
    """Return pending decisions scoped to the requesting user."""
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
    """Report process readiness without contacting an external provider."""
    return {"ready": True}


@app.get("/api/schema", tags=["Company"])
@obs.traced("catalog.read")
def schema(req: Request):
    """Build the operation catalog and configuration visible to the signed-in user."""
    db = req.app.state.db
    with db.engine.connect() as c:
        preload = {}
        user = actor(req, c, preload=preload)
        return catalog(Repository(db, c, user, preload=preload))


@app.post("/api/uploads", tags=["Documents"])
@obs.traced("upload.receive")
def upload(req: Request, upload_data: FileUpload):
    """Stage a private file and optionally attach it to a conversation."""
    b = upload_data.model_dump()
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
            chat.scoped_thread(c, current, b["thread_id"], for_update=True)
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


@app.get("/api/files/{key}", tags=["Documents"])
@obs.traced("file.download")
def download(req: Request, key: str):
    """Authorize and audit a generated offer download while excluding private uploads."""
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


@app.post("/api/proposals", tags=["Approvals"])
@obs.traced("review.request")
def proposal(req: Request, proposal: ProposalRequest):
    """Prepare a reversible preview for a later decision."""
    db = req.app.state.db
    with db.engine.begin() as c:
        a = actor(req, c)
        return propose(db, c, a, proposal.operation, proposal.input)


@app.post("/api/actions/{key}/{verb}", tags=["Approvals"])
@obs.traced("review.transaction")
def review(req: Request, key: str, verb: str, background: BackgroundTasks):
    """Confirm or cancel a scoped proposal and schedule delivery after commit."""
    db = req.app.state.db
    with db.engine.begin() as c:
        result, batch = decide(db, c, actor(req, c), key, verb)
    if batch:
        background.add_task(deliver, db, batch)
    return result


dist = ROOT / "frontend/dist"


@app.get("/", include_in_schema=False)
@app.get("/login", include_in_schema=False)
def index():
    """Serve the built React entry point for the workspace and login page."""
    return FileResponse(dist / "index.html")


app.mount(
    "/assets", StaticFiles(directory=dist / "assets", check_dir=False), name="assets"
)
