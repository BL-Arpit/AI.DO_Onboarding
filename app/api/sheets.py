import re
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from app.core.auth import current_user, write_access
from app.repositories.database import audit, connection
from app.services import sheets
from app.services.excel import export_grid

router = APIRouter(prefix="/api/sheets", tags=["Read-only spreadsheets"])


class Create(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Literal["employees", "accounts"] = "employees"
    title: str = Field(default="Employee list", min_length=1, max_length=160)


@router.post("")
def create(body: Create, user=Depends(write_access)):
    return sheets.create(user, body.source, title=body.title)


@router.get("/{identifier}")
def read(
    identifier: str,
    offset: int = Query(0, ge=0, le=50000),
    limit: int = Query(100, ge=1, le=500),
    search: str = Query("", max_length=200),
    sort: str | None = Query(None, max_length=60),
    direction: Literal["asc", "desc"] = "asc",
    filter_column: str | None = Query(None, max_length=60),
    filter_value: str = Query("", max_length=200),
    user=Depends(current_user),
):
    result = sheets.read(
        user,
        identifier,
        search=search,
        sort=sort,
        direction=direction,
        filter_column=filter_column,
        filter_value=filter_value,
    )
    return {
        **result,
        "rows": result["rows"][offset : offset + limit],
        "offset": offset,
        "limit": limit,
    }


@router.get("/{identifier}/download")
def download(
    identifier: str,
    format: Literal["xlsx", "csv"] = "xlsx",
    search: str = Query("", max_length=200),
    sort: str | None = Query(None, max_length=60),
    direction: Literal["asc", "desc"] = "asc",
    filter_column: str | None = Query(None, max_length=60),
    filter_value: str = Query("", max_length=200),
    user=Depends(current_user),
):
    result = sheets.read(
        user, identifier, "sheets.download", search, sort, direction, filter_column, filter_value
    )
    filename = (re.sub(r"[^a-zA-Z0-9_-]", "-", result["title"])[:60] or "onboarding") + "." + format
    content = export_grid(result["columns"], result["rows"], format)
    with connection() as db:
        audit(db, None, user["id"], "sheet_downloaded", format)
    mime = (
        "text/csv; charset=utf-8"
        if format == "csv"
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    return Response(
        content,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
