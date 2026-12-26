"""Serve raster previews of submitted evidence to authorized HR reviewers only."""
import io
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import APIRouter, HTTPException, Query, Request, Response
from PIL import Image, ImageOps
from sqlalchemy import select

from aido.identity.auth import actor
from aido.storage.database import files, log, require, sha
from aido.storage.repository import Repository
from aido.observability import telemetry as obs

router = APIRouter(tags=["Documents"], prefix="/api/hr/documents")
TYPES = ("application/pdf", "image/png", "image/jpeg")
STATES = ("submitted", "onboarded")


def reviewer(req, c):
    """Authenticate the reviewer and enforce the workspace's HR access settings."""
    a = actor(req, c)
    repo = Repository(req.app.state.db, c, a)
    require(a["role"] in ("hr_admin", "hr_approver") or
            (a["role"] == "owner" and repo.cfg["access"].get("owner_hr")))
    return repo


def linked(doc, person):
    """Check that usable evidence belongs to the employee and is in a reviewable state."""
    return (person and person.get("status") in STATES and doc.get("usable")
            and doc.get("owner") == person.get("owner") and doc.get("sha"))


@router.get("")
@obs.traced("hr.documents")
def submitted(req: Request):
    """List reviewable evidence whose stored file matches the recorded digest."""
    with req.app.state.db.engine.connect() as c:
        repo = reviewer(req, c)
        people = {p["id"]: p for p in repo.query("employees", limit=float("inf"))
                  if p.get("status") in STATES}
        if not people:
            return []
        docs = repo.query("evidence", limit=float("inf"))
        by_file = {d["blob_id"]: d for d in docs if d.get("blob_id")
                   and linked(d, people.get(d.get("employee_id")))}
        result = []
        keys = list(by_file)
        for i in range(0, len(keys), 500):
            q = select(files.c.id, files.c.digest, files.c.mime, files.c.created).where(
                files.c.tenant == repo.tenant, files.c.id.in_(keys[i:i+500]), files.c.mime.in_(TYPES))
            for f in c.execute(q):
                d = by_file[f.id]
                if f.digest == d["sha"]:
                    p = people[d["employee_id"]]
                    result.append(dict(id=d["id"], name=p.get("name"), kind=d["kind"],
                                       status=p["status"], created=f.created))
        return sorted(result, key=lambda r:r["created"], reverse=True)


def raster(raw, mime, page):
    """Decode one bounded page and discard embedded metadata."""
    pages = 1
    try:
        if mime == "application/pdf":
            with TemporaryDirectory() as directory:
                path = Path(directory) / "source.pdf"
                path.write_bytes(raw)
                def run(*args):
                    """Run a PDF utility with a timeout and capture its output."""
                    return subprocess.run(args, check=True, stdout=subprocess.PIPE,
                                          stderr=subprocess.DEVNULL, timeout=12).stdout
                info = run("pdfinfo", str(path))
                count = re.search(rb"(?m)^Pages:\s+(\d+)", info)
                require(count, "Cannot read PDF pages.", 422)
                pages = int(count[1])
                require(page <= pages, "Page unavailable.", 404)
                run("pdftoppm", "-f", str(page), "-l", str(page), "-singlefile",
                    "-scale-to", "1800", "-png", str(path), str(path.parent / "page"))
                raw = (path.parent / "page.png").read_bytes()
        require(page <= pages, "Page unavailable.", 404)
        with Image.open(io.BytesIO(raw), formats=["PNG","JPEG"]) as image:
            require(image.width*image.height <= 25000000, "Image too large to preview.", 413)
            image.thumbnail((1800,1800))
            oriented = ImageOps.exif_transpose(image).convert("RGBA")
            canvas = Image.new("RGB", oriented.size, "white")
            canvas.paste(oriented, mask=oriented.getchannel("A"))
            buf = io.BytesIO()
            canvas.save(buf, "JPEG", quality=88)
            return buf.getvalue(), pages
    except (OSError, ValueError, subprocess.SubprocessError, Image.DecompressionBombError):
        raise HTTPException(422, "Unable to preview this document.") from None


@router.get("/{key}")
@obs.traced("hr.document.preview")
def preview(req: Request, key: str, page: int = Query(1, ge=1)):
    """Authorize a document request and return a rendered preview of the selected page."""
    with req.app.state.db.engine.begin() as c:
        repo = reviewer(req, c)
        doc = repo.get("evidence", key)
        person = repo.get("employees", doc["employee_id"])
        require(linked(doc, person), "Document unavailable.", 404)
        raw = c.execute(select(files.c.content,files.c.mime).where(
            files.c.id == doc.get("blob_id"), files.c.tenant == repo.tenant,
            files.c.digest == doc["sha"], files.c.mime.in_(TYPES))).first()
        require(raw and sha(raw.content) == doc["sha"], "Document unavailable.", 404)
        log(c, repo.a, "document.preview", {"evidence":key,"page":page})
    data, pages = raster(raw.content, raw.mime, page)
    return Response(data, media_type="image/jpeg", headers={
        "X-Page-Count":str(pages), "Content-Disposition":"inline",
        "Cache-Control":"private, no-store","Cross-Origin-Resource-Policy":"same-origin"})
