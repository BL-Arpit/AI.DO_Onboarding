"""Employment state is distinct from document-workflow status and account role."""

import time

from fastapi import HTTPException

from app.core.features import employment_enabled
from app.repositories.database import audit
from app.security.policy import authorize_feature

COLUMNS = ("employment_status", "status_reason", "status_changed_at", "status_changed_by")


def pending(db, table, identifier, actor=None):
    if employment_enabled():
        # table is an internal constant, never request/model input.
        if table not in ("users", "employees"):
            raise ValueError("Unknown employment record.")
        db.execute(
            f"UPDATE {table} SET employment_status='inactive',status_reason='pending_verification',status_changed_at=?,status_changed_by=? WHERE id=?",
            (time.time(), actor, identifier),
        )


def transition(db, actor, employee_id, state, reason=None, expected_version=None):
    authorize_feature(actor, "employment.manage")
    row = db.execute(
        "SELECT * FROM employees WHERE id=? AND tenant_id=?", (employee_id, actor["tenant_id"])
    ).fetchone()
    if not row:
        raise HTTPException(404, "Employee unavailable.")
    if expected_version is not None and row["version"] != expected_version:
        raise HTTPException(409, "Employee changed. Review again.")
    if (
        state not in ("active", "inactive")
        or (state == "active" and reason is not None)
        or (state == "inactive" and reason not in ("offboarded", "hr_deactivated"))
    ):
        raise HTTPException(422, "Invalid employment transition.")
    if row["employment_status"] == state and row["status_reason"] == reason:
        raise HTTPException(409, "Employee is already in that employment state.")
    if state == "active" and row["deleted_at"] is not None:
        raise HTTPException(409, "Restore the offboarded account before reactivation.")
    now = time.time()
    db.execute(
        "UPDATE employees SET employment_status=?,status_reason=?,status_changed_at=?,status_changed_by=?,version=version+1 WHERE id=?",
        (state, reason, now, actor["id"], employee_id),
    )
    if row["user_id"]:
        db.execute(
            "UPDATE users SET employment_status=?,status_reason=?,status_changed_at=?,status_changed_by=? WHERE id=? AND role='employee'",
            (state, reason, now, actor["id"], row["user_id"]),
        )
        if state == "inactive":
            db.execute("DELETE FROM auth_sessions WHERE user_id=?", (row["user_id"],))
    audit(db, employee_id, actor["id"], "employment_changed", state + ":" + (reason or ""))
    return {"id": employee_id, "employment_status": state, "status_reason": reason}


def check_login(row):
    if (
        employment_enabled()
        and row["role"] == "employee"
        and row["status_reason"] in ("offboarded", "hr_deactivated")
    ):
        raise HTTPException(401, "Invalid email or password.")


def session_fields(row, path, method):
    if not employment_enabled() or row["role"] != "employee":
        return {}
    check_login(row)
    restricted = (
        row["employment_status"] == "inactive" and row["status_reason"] == "pending_verification"
    )
    if restricted:
        allowed = (
            path
            in (
                "/api/auth/session",
                "/api/auth/logout",
                "/api/auth/password",
                "/api/auth/password/create",
            )
            or path.startswith("/api/agent/")
            or path.startswith("/api/actions/")
            or path.startswith("/api/conversations")
            or path == "/api/features"
            or path == "/api/onboarding/me"
            or path.startswith("/api/onboarding/me/")
            or path.startswith("/api/auth/google/")
            or path.startswith("/api/offers/")
            or (method == "DELETE" and path.startswith("/api/feature-actions/"))
            or path.startswith("/api/onboarding/documents/")
        )
        if not allowed:
            raise HTTPException(403, "Complete your onboarding before using this feature.")
    return {
        "employment_status": row["employment_status"],
        "status_reason": row["status_reason"],
        "restricted": restricted,
    }
