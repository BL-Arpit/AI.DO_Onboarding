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

# Optional feature actions: never accept a role from a model, Markdown or URL.
FEATURE_ACTIONS = {
    'company_config.read': ('super_admin',),
    'company_config.write': ('super_admin',),
    'employment.manage': ('super_admin', 'owner', 'hr_admin'),
    'sheets.create': ('super_admin', 'owner', 'hr_admin'),
    'sheets.read': ('super_admin', 'owner', 'hr_admin'),
    'sheets.download': ('super_admin', 'owner', 'hr_admin'),
    'offer.generate': ('super_admin', 'owner', 'hr_admin'),
    'offer.send': ('super_admin', 'owner', 'hr_admin'),
    'offer.verify': ('super_admin', 'owner', 'hr_admin'),
    'offer.read': ('super_admin', 'owner', 'hr_admin', 'employee'),
    'offer.upload': ('super_admin', 'owner', 'hr_admin', 'employee'),
    'identity.link': ('super_admin', 'owner', 'hr_admin', 'employee'),
    'identity.unlink': ('super_admin', 'owner', 'hr_admin', 'employee'),
}
INVITE_ROLES = {'super_admin': ('owner',), 'owner': ('hr_admin',), 'hr_admin': ('employee',), 'employee': ()}


def authorize_feature(actor, action, target=None):
    if actor.get('must_change') or actor.get('role') not in FEATURE_ACTIONS.get(action, ()):
        raise HTTPException(403, 'This feature action is unavailable for your role.')
    if target is not None:
        if target['tenant_id'] != actor['tenant_id']:
            raise HTTPException(404, 'Resource unavailable.')
        if actor['role'] == 'employee' and target.get('user_id') != actor['id']:
            raise HTTPException(404, 'Resource unavailable.')


def authorize_invitation(actor, role, tenant_id):
    if actor.get('must_change') or role not in INVITE_ROLES.get(actor['role'], ()):
        raise HTTPException(403, 'This invitation is unavailable for your role.')
    if tenant_id != actor['tenant_id']:
        raise HTTPException(404, 'Resource unavailable.')
