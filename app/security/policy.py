"""Canonical role rules. Model output and Markdown cannot grant permissions."""

from fastapi import HTTPException

from app.core.deployment import deployment_json

READ_ROLES = {
    key: tuple(value) for key, value in deployment_json("access-policy.json")["READ_ROLES"].items()
}
EDIT_ROLES = {
    key: tuple(value) for key, value in deployment_json("access-policy.json")["EDIT_ROLES"].items()
}


def authorize_account(actor, target, *, write=False):
    from app.engine.catalog import current
    from app.engine.policy import authorize
    from app.repositories.database import connection

    with connection() as db:
        current(db, actor["tenant_id"])
        return authorize(db, actor, "accounts", "update" if write else "read", target)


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


# Optional feature actions: never accept a role from a model, Markdown or URL.
FEATURE_ACTIONS = {
    key: tuple(value)
    for key, value in deployment_json("access-policy.json")["FEATURE_ACTIONS"].items()
}
INVITE_ROLES = {
    key: tuple(value)
    for key, value in deployment_json("access-policy.json")["INVITE_ROLES"].items()
}


def authorize_feature(actor, action, target=None):
    from app.engine.catalog import current
    from app.engine.policy import authorize
    from app.repositories.database import connection

    with connection() as db:
        current(db, actor["tenant_id"])
        return authorize(db, actor, "action:" + action, "execute", target)


def authorize_invitation(actor, role, tenant_id):
    if tenant_id != actor["tenant_id"]:
        raise HTTPException(404, "Resource unavailable.")
    return authorize_feature(actor, "invite." + role)
