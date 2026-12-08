"""Phase 4: Equivalence matrix test for rules.md compiler and authorize()."""

import pytest
from fastapi import HTTPException

from app.config_md.rules_md import compile_rules, parse_rules_md
from app.core.config import ROOT
from app.repositories.database import connection, initialize
from app.security.policy import authorize, authorize_feature


def _actor(role, tenant_id="t1", uid="u1", must_change=False):
    return {"id": uid, "role": role, "tenant_id": tenant_id, "must_change": must_change}


def test_default_rules_md_compiles_and_enforces_guardrails(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "rules.sqlite"))
    initialize()
    md = (ROOT / "app/templates/rules.md").read_text(encoding="utf-8")
    with connection() as db:
        parsed = compile_rules(db, "t1", md, version=1)
    assert "owner" in parsed["roles"]
    assert "hr_admin" in parsed["roles"]
    assert "manager" in parsed["roles"]
    assert "employee" in parsed["roles"]

    with pytest.raises(HTTPException) as exc:
        parse_rules_md("# Who can see what\n| Role | Employees |\n| Employee | everyone |\n")
    assert exc.value.status_code == 422

    with pytest.raises(HTTPException) as exc2:
        parse_rules_md("# Rules\n- disable tenant isolation\n")
    assert exc2.value.status_code == 422


@pytest.mark.parametrize("role", ["super_admin", "owner", "hr_admin", "employee"])
@pytest.mark.parametrize(
    "resource,action,feature_key",
    [
        ("employment", "manage", "employment.manage"),
        ("sheets", "read", "sheets.read"),
        ("offer", "generate", "offer.generate"),
        ("offer", "read", "offer.read"),
        ("identity", "link", "identity.link"),
    ],
)
def test_authorize_equivalence_matrix(tmp_path, monkeypatch, role, resource, action, feature_key):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "eq.sqlite"))
    initialize()
    actor = _actor(role)
    target = {"tenant_id": "t1", "user_id": "u1" if role == "employee" else "other"}

    old_ok = True
    try:
        authorize_feature(actor, feature_key, target=target)
    except HTTPException:
        old_ok = False

    new_ok = True
    with connection() as db:
        try:
            authorize(actor, resource, action, target=target, db=db)
        except HTTPException:
            new_ok = False

    assert new_ok == old_ok
