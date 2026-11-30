"""Canonical role rules. Model output and Markdown cannot grant permissions."""

from fastapi import HTTPException

READ_ROLES = {
    "super_admin": ("super_admin", "owner", "hr_admin", "employee"),
    "owner": ("super_admin", "owner", "hr_admin", "employee"),
    "hr_admin": ("hr_admin", "employee"),
    "employee": ("employee",),
}
EDIT_ROLES = {
    "super_admin": ("super_admin", "owner", "hr_admin", "employee"),
    "owner": ("hr_admin", "employee"),
    "hr_admin": ("employee",),
    "employee": (),
}


def authorize_account(actor, target, *, write=False):
    if actor.get("must_change"):
        raise HTTPException(403, "Change your temporary password first.")
    if actor["tenant_id"] != target["tenant_id"]:
        raise HTTPException(404, "Account unavailable.")
    if actor["tenant_id"] == "default" and actor["id"] != target["id"]:
        raise HTTPException(404, "Account unavailable.")
    roles = EDIT_ROLES if write else READ_ROLES
    if target["role"] not in roles.get(actor["role"], ()):
        raise HTTPException(
            403, "Your role cannot edit this account." if write else "Account unavailable."
        )
    if write and target["role"] == "super_admin" and target["id"] != actor["id"]:
        raise HTTPException(404, "Account unavailable.")
    if actor["role"] == "employee" and target["id"] != actor["id"]:
        raise HTTPException(404, "Account unavailable.")


def vector_filter(actor):
    """Master/slave are logical views; even owners always have a tenant filter."""
    role = actor["role"]
    if role not in READ_ROLES or actor.get("must_change"):
        raise HTTPException(403, "Context unavailable.")
    must = [{"key": "tenant_id", "match": {"value": actor["tenant_id"]}}]
    must.append({"key": "subject_role", "match": {"any": list(READ_ROLES[role])}})
    if role == "employee":
        must.append({"key": "user_id", "match": {"value": actor["id"]}})
    return {"must": must}
