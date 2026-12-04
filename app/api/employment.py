from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.core.auth import write_access
from app.repositories.database import connection
from app.security.policy import authorize_feature
from app.services import employment, feature_actions

router = APIRouter(prefix="/api/employment", tags=["Employment status"])


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: Literal["active", "inactive"]
    reason: Literal["offboarded", "hr_deactivated"] | None = None
    version: int = Field(ge=1)


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation_id: str = Field(pattern=r"^[a-f0-9]{32}$")


@router.post("/{employee_id}/preview")
def preview(employee_id: str, body: Change, user=Depends(write_access)):
    authorize_feature(user, "employment.manage")
    with connection() as db:
        from fastapi import HTTPException

        if not db.execute(
            "SELECT id FROM employees WHERE id=? AND tenant_id=?", (employee_id, user["tenant_id"])
        ).fetchone():
            raise HTTPException(404, "Employee unavailable.")
    return feature_actions.propose(
        user, "employment.change", {"id": employee_id, **body.model_dump()}
    )


@router.post("/confirm")
def confirm(body: Confirm, user=Depends(write_access)):
    authorize_feature(user, "employment.manage")
    return feature_actions.consume(
        user,
        body.confirmation_id,
        "employment.change",
        lambda db, p: employment.transition(
            db, user, p["id"], p["state"], p["reason"], p["version"]
        ),
    )
