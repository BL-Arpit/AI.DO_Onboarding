from fastapi import APIRouter, Depends, HTTPException

from app.core.auth import write_access
from app.repositories.database import audit, connection

router = APIRouter(prefix="/api/feature-actions", tags=["Feature confirmations"])


@router.delete("/{token}")
def cancel(token: str, user=Depends(write_access)):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT id FROM feature_confirmations WHERE id=? AND actor=? AND tenant_id=? AND used=0",
            (token, user["id"], user["tenant_id"]),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Confirmation unavailable.")
        db.execute("UPDATE feature_confirmations SET used=1 WHERE id=?", (token,))
        audit(db, None, user["id"], "feature_cancelled")
    return {"cancelled": True}
