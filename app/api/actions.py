"""Generic confirmation and cancellation endpoints for pending_actions."""

from fastapi import APIRouter, Depends, HTTPException

from app.core.auth import write_access
from app.services.pending_actions import cancel_plan, confirm_plan

router = APIRouter(prefix="/api/actions", tags=["Actions"])


def _default_executor(db, operation, steps, payload):
    from app.agent.tools import execute_confirmed_steps

    return execute_confirmed_steps(db, operation, steps, payload)


@router.post("/{token}/confirm")
def confirm(token: str, user=Depends(write_access)):
    if not token or len(token) > 64:
        raise HTTPException(422, "Invalid confirmation token.")
    return confirm_plan(user, token, _default_executor)


@router.post("/{token}/cancel")
def cancel(token: str, user=Depends(write_access)):
    if not token or len(token) > 64:
        raise HTTPException(422, "Invalid confirmation token.")
    return cancel_plan(user, token)
