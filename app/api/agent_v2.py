"""Opt-in engine endpoints. Every write uses the same action proposal service."""

import json

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi import Query as QueryParam
from pydantic import BaseModel, ConfigDict, Field

from app.core.auth import current_user, write_access
from app.engine import actions, catalog, configuration, views
from app.engine.policy import authorize
from app.engine.query import Query, query
from app.engine.storage import audit, version
from app.repositories.database import connection

router = APIRouter(tags=["Agent V2"])


class ConfigDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    company_md: str = Field(max_length=100000)
    rules_md: str = Field(max_length=100000)
    expected_version: int = Field(ge=1)
    resolutions: dict[str, str] = Field(default_factory=dict, max_length=500)
    step_mapping: dict[str, str] = Field(default_factory=dict, max_length=500)


class ActionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    steps: list[dict] = Field(min_length=1, max_length=12)


class ConfirmBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bulk_ack: bool = False


class AssistantDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=3000)
    company_md: str = Field(max_length=100000)
    rules_md: str = Field(max_length=100000)


@router.get("/api/agent/schema")
def describe(actor=Depends(current_user)):
    with connection() as db:
        catalog.current(db, actor["tenant_id"])
        return catalog.describe(db, actor)


@router.post("/api/agent/query")
def query_records(body: Query, actor=Depends(write_access)):
    with connection() as db:
        return query(db, actor, body.model_dump())


@router.post("/api/agent/views/open/{view_id}")
def open_view(view_id: str, actor=Depends(write_access)):
    with connection() as db:
        catalog.current(db, actor["tenant_id"])
        return views.open_view(db, actor, view_id)


@router.get("/api/config-studio")
def studio(actor=Depends(current_user)):
    with connection() as db:
        result = catalog.current(db, actor["tenant_id"])
        authorize(db, actor, "configuration", "publish")
        simple = db.execute(
            "SELECT compiled FROM config_versions WHERE tenant_id=? ORDER BY version LIMIT 1",
            (actor["tenant_id"],),
        ).fetchone()
        result["simple_company"] = json.loads(simple["compiled"])["company"]
        return result


@router.post("/api/config-studio/assistant")
def assistant(body: AssistantDraft, actor=Depends(write_access)):
    with connection() as db:
        catalog.current(db, actor["tenant_id"])
        authorize(db, actor, "configuration", "publish")
    from app.services.agent_entry import studio_turn

    return studio_turn(body.model_dump(), actor)


@router.post("/api/config-studio/preview")
def preview(body: ConfigDraft, actor=Depends(write_access)):
    with connection() as db:
        result = configuration.preview(
            db, actor, body.company_md, body.rules_md, body.resolutions, body.step_mapping
        )
        if result["expected_version"] != body.expected_version:
            raise HTTPException(409, "Settings changed. Refresh before reviewing.")
        return result


@router.post("/api/config-studio/propose")
def propose_config(body: ConfigDraft, actor=Depends(write_access)):
    return actions.propose(
        actor, [{"action": "configuration.publish", "arguments": body.model_dump()}]
    )


@router.get("/api/config-studio/versions")
def versions(actor=Depends(current_user)):
    with connection() as db:
        authorize(db, actor, "configuration", "publish")
        return [
            dict(row)
            for row in db.execute(
                "SELECT version,actor,created FROM config_versions WHERE tenant_id=? ORDER BY version DESC",
                (actor["tenant_id"],),
            )
        ]


@router.post("/api/config-studio/undo/{version}")
def undo(version: int, actor=Depends(write_access)):
    with connection() as db:
        payload = configuration.rollback_payload(db, actor, version)
    return actions.propose(actor, [{"action": "configuration.publish", "arguments": payload}])


@router.post("/api/actions/propose")
def propose(body: ActionBody, actor=Depends(write_access)):
    return actions.propose(actor, body.steps)


@router.post("/api/actions/{token}/confirm")
def confirm(token: str, body: ConfirmBody, actor=Depends(write_access)):
    return actions.confirm(actor, token, body.bulk_ack)


@router.post("/api/actions/{token}/cancel")
def cancel(token: str, actor=Depends(write_access)):
    return actions.cancel(actor, token)


@router.get("/api/agent/views/{identifier}")
def read_view(
    identifier: str,
    limit: int = QueryParam(100, ge=1, le=1000),
    offset: int = QueryParam(0, ge=0),
    actor=Depends(current_user),
):
    with connection() as db:
        return views.read_view(db, actor, identifier, limit, offset)


@router.get("/api/agent/views/{identifier}/download/{kind}")
def download(identifier: str, kind: str, actor=Depends(current_user)):
    with connection() as db:
        content, mime = views.export(db, actor, identifier, kind)
    return Response(
        content,
        media_type=mime,
        headers={
            "Content-Disposition": 'attachment; filename="records.'
            + ("csv" if kind == "csv" else "xlsx")
            + '"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/api/agent/traces/{identifier}")
def trace(identifier: str, actor=Depends(current_user)):
    with connection() as db:
        row = db.execute(
            "SELECT trace FROM agent_traces WHERE tenant_id=? AND actor=? AND id=?",
            (actor["tenant_id"], actor["id"], identifier),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Trace unavailable.")
        saved = json.loads(row["trace"])
        if (
            saved.get("catalog_version") != version(db, actor["tenant_id"])
            or saved.get("actor_role") != actor["role"]
        ):
            raise HTTPException(409, "Trace access changed with the company policy.")
        audit(db, actor, "pii.read", "agent_trace", {"trace_id": identifier})
        return saved
