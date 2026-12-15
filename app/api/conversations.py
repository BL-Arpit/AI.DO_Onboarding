"""Private agent conversations; every text turn uses the V2 tool loop."""

from copy import deepcopy

from fastapi import APIRouter, Depends, HTTPException
from pymongo.errors import PyMongoError

from app.core.auth import current_user, write_access
from app.engine.policy import authorize
from app.repositories import conversations
from app.repositories.database import connection
from app.schemas.agent import Turn
from app.services.agent_entry import turn as agent_turn

router = APIRouter(prefix="/api/conversations", tags=["Agent conversations"])


def _require_access(actor):
    with connection() as db:
        from app.engine import catalog

        catalog.current(db, actor["tenant_id"])
        authorize(db, actor, "catalog", "read")


def _storage(fn, *args):
    try:
        return fn(*args)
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
    return _storage(conversations.older, user["id"], thread_id, before)


@router.post("/{thread_id}/turn")
def turn(thread_id: str, body: Turn, user=Depends(write_access)):
    _require_access(user)
    thread = _storage(conversations.acquire, user["id"], thread_id)
    state = deepcopy(thread["state"])
    try:
        text, card = agent_turn(thread, state, body, user)
        return _storage(conversations.finish, thread, body.text, text, card, state)
    except Exception:
        conversations.release(thread)
        raise
