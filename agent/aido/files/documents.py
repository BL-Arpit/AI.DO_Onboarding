"""Stage user-owned documents, OCR scanned PDFs and images, and read spreadsheet rows."""

from aido.observability import telemetry as obs


import io, subprocess, zipfile, base64, tempfile
from pathlib import Path
from docx import Document
from openpyxl import load_workbook
import xlrd
import json, re
from decimal import Decimal
from aido.identity.policy import path
from fastapi import HTTPException
from aido.storage.database import files, log, now, require, sha, uid


@obs.traced("ocr.command")
def command(*args):
    """Run a document extraction utility with bounded execution time."""
    return (
        subprocess.run(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=35,
            check=True,
        )
        .stdout.decode(errors="replace")
        .strip()
    )


MAX_COLUMNS = 256


def check_sheet_size(rows, columns):
    """Reject workbooks outside the supported row and column limits."""
    require(rows <= 2001, "Workbook exceeds 2,000 data rows.", 422)
    require(columns <= MAX_COLUMNS,
            f"Workbook has {columns} columns. Maximum is {MAX_COLUMNS}.", 422)
    require(rows * columns <= 200100,
            "Workbook exceeds 200,100 cells. Split it into smaller batches.", 422)


@obs.traced("document.extract")
def extract(name, raw):
    """Detect the supported file format and extract text or worksheet rows."""
    ext = Path(name).suffix.lower()
    if ext in (".docx", ".xlsx"):
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            require(
                sum(x.file_size for x in z.infolist()) < 40000000,
                "Expanded document too large.",
                413,
            )
    if ext == ".docx":
        doc = Document(io.BytesIO(raw))
        return (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "\n".join(
                [p.text for p in doc.paragraphs]
                + [cell.text for t in doc.tables for r in t.rows for cell in r.cells]
            ),
        )
    if ext in (".xls", ".xlsx"):
        if ext == ".xlsx":
            book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            try:
                sheet = book.worksheets[0]
                if sheet.max_row is None or sheet.max_column is None:
                    sheet.calculate_dimension(force=True)
                check_sheet_size(sheet.max_row, sheet.max_column)
                data = list(sheet.iter_rows(values_only=True))
            finally:
                book.close()
        else:
            sheet = xlrd.open_workbook(file_contents=raw).sheet_by_index(0)
            check_sheet_size(sheet.nrows, sheet.ncols)
            data = [sheet.row_values(i) for i in range(sheet.nrows)]
        require(len(data) > 1, "Include a header and at least one row.", 422)
        keys = [str(k or "").strip().lower().replace(" ", "_") for k in data[0]]
        require(
            all(0 < len(k) <= 256 for k in keys) and len(set(keys)) == len(keys),
            "Use unique, nonempty column names.",
            422,
        )
        data = [data[0]] + [
            row for row in data[1:] if any(v is not None and v != "" for v in row)
        ]
        require(len(data) > 1, "Workbook has no data rows.", 422)
        return "application/vnd.ms-excel", json.dumps(
            [dict(zip(keys, row)) for row in data[1:]], default=str, allow_nan=False
        )
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "source"
        f.write_bytes(raw)
        if ext == ".pdf" and raw.startswith(b"%PDF-"):
            text = command("pdftotext", "-l", "10", str(f), "-")
            if not text:
                command(
                    "pdftoppm",
                    "-l",
                    "10",
                    "-scale-to",
                    "1800",
                    "-png",
                    str(f),
                    tmp + "/page",
                )
                text = "\n".join(
                    command("tesseract", str(p), "stdout")
                    for p in sorted(Path(tmp).glob("page*.png"))
                )
            return "application/pdf", text
        if (ext == ".png" and raw.startswith(b"\x89PNG")) or (
            ext in (".jpg", ".jpeg") and raw.startswith(b"\xff\xd8")
        ):
            return "image/png" if ext == ".png" else "image/jpeg", command(
                "tesseract", str(f), "stdout"
            )
    raise HTTPException(415, "Choose PDF, DOCX, PNG, JPEG, XLS or XLSX.")


@obs.traced("document.stage")
def prepare(b):
    """Validate an uploaded name and base64 payload before staging any database writes."""
    name = Path(str(b.get("filename", "")).replace("\\", "/")).name[:150]
    try:
        raw = base64.b64decode(b["base64"], validate=True)
        require(0 < len(raw) <= 10485760, "Upload a nonempty file up to 10 MB.", 413)
        mime, text = extract(name, raw)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, "Unable to read the supplied document.")
    require(len(text) <= 2000000, "Extracted text exceeds the limit.", 413)
    return name, raw, mime, text


def stage(c, a, prepared):
    """Persist the prepared file and return its upload metadata."""
    name, raw, mime, text = prepared
    key = uid()
    obs.annotate(file_ref=obs.file_ref(key))
    c.execute(
        files.insert().values(
            id=key,
            tenant=a["tenant"],
            actor=a["id"],
            filename=name,
            content=raw,
            mime=mime,
            text=text,
            digest=sha(raw),
            created=now(),
        )
    )
    log(c, a, "file.staged", {"id": key})
    return dict(id=key, filename=name, mime=mime)


@obs.traced("offer.generate")
def offer_file(c, a, r, cfg):
    """Render the configured offer template and store the generated document."""
    doc = Document()
    amounts = r["terms"].get("compensation", [])
    context = {
        "record": r,
        "company": cfg["company"],
        "annual_total": sum(Decimal(str(v["annual_amount"])) for v in amounts),
        "compensation": "\n".join(
            f"{v['label']}: {v['annual_amount']}" for v in amounts
        ),
    }
    template = cfg.get("templates", {}).get("offer")
    if template:
        doc.add_paragraph(
            re.sub(
                r"{{([a-zA-Z0-9_.]+)}}",
                lambda m: str(path(context, m[1]) or ""),
                template,
            )
        )
    else:
        doc.add_heading("Offer letter", 0)
        doc.add_paragraph(r["employee_name"])
        for k, v in r["terms"].items():
            doc.add_paragraph(f"{k}: {v}")
    stream = io.BytesIO()
    doc.save(stream)
    return [
        stage(
            c,
            a,
            prepare(
                {
                    "filename": "offer.docx",
                    "base64": base64.b64encode(stream.getvalue()),
                }
            ),
        )["id"]
    ]
