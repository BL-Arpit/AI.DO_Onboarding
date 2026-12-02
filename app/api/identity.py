"""A factual identity API shared by chat and direct HTTP clients."""

from fastapi import APIRouter, Depends, Query

from app.core.auth import current_user
from app.services.identity import read

router = APIRouter(prefix="/api/identity", tags=["Current identity"])


@router.get("")
def identity(
    subject: str = "self",
    target: str = Query(default="", max_length=254),
    user=Depends(current_user),
):
    return read(user, subject, target)
