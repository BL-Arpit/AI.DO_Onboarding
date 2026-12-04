from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from app.api.employment import Confirm
from app.core.auth import current_user, write_access
from app.core.config import ROOT
from app.repositories.database import connection
from app.security.policy import authorize_feature
from app.services import company_config as service
from app.services import feature_actions
from app.services.tenant_metadata import configuration

router = APIRouter(prefix="/api/company-config", tags=["Company Markdown"])


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")
    markdown: str = Field(max_length=102400)


@router.get("/template")
def template(user=Depends(current_user)):
    authorize_feature(user, "company_config.read")
    return Response(
        (ROOT / "app/templates/company_config.template.md").read_text(),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="company_config.md"'},
    )


@router.post("/validate")
def validate(body: Input, user=Depends(write_access)):
    authorize_feature(user, "company_config.write")
    config, warnings = service.parse(body.markdown)
    return {"configuration": config.model_dump(), "warnings": warnings}


@router.post("/upload")
def upload(file: UploadFile = File(...), user=Depends(write_access)):
    authorize_feature(user, "company_config.write")
    raw = file.file.read(102401)
    if len(raw) > 102400:
        raise HTTPException(413, "Company Markdown exceeds 100 KB.")
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise HTTPException(422, "Use a UTF-8 Markdown file.") from None
    return validate(Input(markdown=text), user)


@router.post("/preview")
def preview(body: Input, user=Depends(write_access)):
    authorize_feature(user, "company_config.write")
    config, warnings = service.parse(body.markdown)
    service.normalize(config)
    old = configuration(user["tenant_id"])
    proposal = feature_actions.propose(
        user,
        "company_config.apply",
        {
            "markdown": body.markdown,
            "configuration": config.model_dump(),
            "expected_version": old["version"],
        },
    )
    return {
        **proposal,
        "diff": service.diff(old, config.schema_definition().model_dump()),
        "company_name": config.company.display_name,
        "owner_invitation": config.owner.model_dump(),
        "warnings": warnings,
    }


@router.post("/apply")
def apply(body: Confirm, user=Depends(write_access)):
    authorize_feature(user, "company_config.write")
    result = feature_actions.consume(
        user, body.confirmation_id, "company_config.apply", lambda db, p: service.apply(db, user, p)
    )
    from app.api.onboarding import deliver

    invitation = result.pop("_invitation")
    delivery = result.pop("_delivery")
    result["invitations"] = deliver(delivery, [invitation]) if invitation else []
    return result


@router.get("/versions")
def versions(user=Depends(current_user)):
    authorize_feature(user, "company_config.read")
    with connection() as db:
        return [
            dict(r)
            for r in db.execute(
                "SELECT version,markdown,created FROM company_config_md_versions WHERE tenant_id=? ORDER BY version DESC LIMIT 100",
                (user["tenant_id"],),
            ).fetchall()
        ]


@router.post("/rollback/{version}/preview")
def rollback(version: int, user=Depends(write_access)):
    authorize_feature(user, "company_config.write")
    with connection() as db:
        row = db.execute(
            "SELECT markdown FROM company_config_md_versions WHERE tenant_id=? AND version=?",
            (user["tenant_id"], version),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Configuration version unavailable.")
    return preview(Input(markdown=row["markdown"]), user)
