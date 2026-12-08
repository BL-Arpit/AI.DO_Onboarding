"""Private, role-scoped onboarding conversations."""
from collections.abc import Callable
from copy import deepcopy

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pymongo.errors import PyMongoError

from app.api.onboarding import permit
from app.core.auth import current_user, write_access
from app.repositories import conversations


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=3000)
    action: str | None = None
    fields: dict | None = None
    confirmation_id: str | None = Field(default=None, max_length=32)
    organization_id: str | None = Field(default=None, max_length=40)
    setup: dict | None = None
    payload: dict | None = None
    draft_id: str | None = Field(default=None, max_length=32)


def attach_to(request, state, file, document_type, user):
    from app.api import onboarding

    if user["role"] == "employee":
        person = onboarding.document(request, file, document_type, user=user)
        return "Document received. It is saved for your application; HR has not approved it yet.", {"type": "profile", "profile": person}
    preview = onboarding.preview(request, file, user=user)
    return f"Previewed {len(preview['accepted'])} accepted and {len(preview['rejected'])} rejected rows.", {"type": "import", **preview}

router = APIRouter(prefix="/api/conversations", tags=["Conversations"])


def _require_access(user):
    permit(user, "super_admin", "owner", "hr_admin", "employee")


def _storage(operation: Callable, *args):
    try:
        return operation(*args)
    except PyMongoError:
        raise HTTPException(503, "Conversation storage is temporarily unavailable.") from None


@router.get("")
def listing(user=Depends(current_user)):
    _require_access(user)
    return {"conversations": _storage(conversations.list_threads, user["id"])}


@router.post("", status_code=201)
def create(user=Depends(write_access)):
    _require_access(user)
    return _storage(conversations.create, user["id"])


@router.get("/{thread_id}")
def detail(thread_id: str, user=Depends(current_user)):
    _require_access(user)
    return conversations.public(_storage(conversations.read, user["id"], thread_id))


@router.get("/{thread_id}/older")
def older(thread_id: str, before: int, user=Depends(current_user)):
    _require_access(user)
    return _storage(conversations.older,user["id"],thread_id,before)


def _run_action(user_id, thread_id, text, action):
    thread = _storage(conversations.acquire, user_id, thread_id)
    state = deepcopy(thread["state"])
    try:
        thread["recalled_messages"] = []
        try:
            reply, data = action(thread, state)
        except ValidationError:
            reply, data = "Check the supplied fields and try again.", None
        except HTTPException as exc:
            if exc.status_code not in {400, 404, 409, 413, 415, 422, 429} or not isinstance(exc.detail, str):
                raise
            reply, data = exc.detail, None
            if exc.status_code == 429:
                # Keep the attempted turn visible without presenting it as a successful action.
                # Roll back planner-only mutations; a blocked decision must not change drafts.
                state = deepcopy(thread["state"])
                retry = (exc.headers or {}).get("Retry-After", "10")
                data = {"type": "provider_blocked", "status": "blocked", "retry_after": retry}
        from app.core.features import enabled
        if enabled('FEATURE_SHEET_VIEWER') and data is not None:
            from app.services.sheets import for_chat
            from app.core.context import actor_context
            sheet=for_chat(actor_context.get(),data)
            if sheet:data={**data,'sheet':sheet}
        stored_data = deepcopy(data) if enabled('FEATURE_GOOGLE_LOGIN') else data
        if enabled('FEATURE_GOOGLE_LOGIN') and isinstance(stored_data,dict):
            for invitation in stored_data.get('invitations',[]):
                invitation.pop('invite_link',None)
        result=_storage(conversations.finish, thread, text, reply, stored_data, state)
        if isinstance(data, dict) and data.get("type") == "provider_blocked":
            result["turn_outcome"] = data
        if enabled('FEATURE_GOOGLE_LOGIN') and data is not None and result.get('messages'):
            result['messages'][-1]['data']=data
        # This runs after the business transaction has committed; failure cannot undo it.
        from app.services.context_index import drain
        from app.services.tenant_metadata import tenant_context
        drain(tenant_context.get(),limit=10)
        return result
    except Exception:
        conversations.release(thread)
        raise


@router.post("/{thread_id}/turn")
def turn(thread_id: str, body: Turn, user=Depends(write_access)):
    _require_access(user)
    from app.agent.loop import run_agent_v2

    return _run_action(
        user["id"],
        thread_id,
        body.text,
        lambda thread, state: run_agent_v2(thread, state, body, user),
    )


@router.post("/{thread_id}/attachment")
def attachment(
    thread_id: str,
    request: Request,
    file: UploadFile = File(...),
    document_type: str | None = Form(default=None, max_length=30),
    user=Depends(write_access),
):
    _require_access(user)
    name = (file.filename or "document").replace("\\", "/").rsplit("/", 1)[-1][:120]
    return _run_action(
        user["id"], thread_id, f"Attached {name}",
        lambda _, state: attach_to(request, state, file, document_type, user),
    )
