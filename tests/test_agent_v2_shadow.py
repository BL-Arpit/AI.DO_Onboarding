"""Partial shadow comparison: missing scenarios explicitly block the cutover gate."""

# ruff: noqa: F811
import json
import os
from pathlib import Path

from app.engine import actions
from app.repositories.database import connection
from tests.test_agent_v2_engine import engine  # noqa: F401
from tests.test_company_roleplays import isolate_external_services, world  # noqa: F401


def test_account_correction_final_state_matches_legacy(engine, tmp_path):
    w, (_, _, hr, _), eid, _ = engine
    browser = w.login("engine-hr@example.org", "permanent-password-123")
    target = w.account(browser, "engine-employee@example.org")

    def snapshot():
        with connection() as db:
            user = dict(
                db.execute(
                    "SELECT name,email,role,disabled,account_version FROM users WHERE id=?",
                    (target["id"],),
                ).fetchone()
            )
            employee = dict(
                db.execute(
                    "SELECT name,email,phone,status,verification,version FROM employees WHERE id=?",
                    (eid,),
                ).fetchone()
            )
        return {"user": user, "employee": employee}

    before = snapshot()
    w.correct(browser, target, {"name": "Corrected Person", "phone": "9998887776"})
    old_state = snapshot()
    with connection() as db:
        db.execute(
            "UPDATE users SET name=?,email=?,account_version=? WHERE id=?",
            (
                before["user"]["name"],
                before["user"]["email"],
                before["user"]["account_version"],
                target["id"],
            ),
        )
        e = before["employee"]
        db.execute(
            "UPDATE employees SET name=?,email=?,phone=?,status=?,verification=?,version=? WHERE id=?",
            tuple(e[k] for k in ("name", "email", "phone", "status", "verification", "version"))
            + (eid,),
        )
    proposal = actions.propose(
        hr,
        [
            {
                "action": "account.update",
                "arguments": {
                    "id": target["id"],
                    "changes": {"name": "Corrected Person", "phone": "9998887776"},
                },
            }
        ],
    )
    result = actions.confirm(hr, proposal["token"])
    assert result["status"] == "completed"
    new_state = snapshot()
    assert old_state == new_state
    report = {
        "cutover_allowed": False,
        "compared": [
            {
                "scenario": "HR corrects employee name and phone",
                "old_status": "confirmed",
                "new_status": result["status"],
                "final_primary_state_equal": old_state == new_state,
                "state": new_state,
            }
        ],
        "excluded_from_primary_state_diff": [
            "Random proposal IDs",
            "Audit and trace rows (both retained)",
            "Invitation/job lifecycle",
            "Conversation wording",
        ],
        "unmatched_required_scenarios": [
            "Company creation and initial owner invitation",
            "Full native old/new chat transcripts per role",
            "Document upload/review/step completion",
            "Offer send, signed return and employment activation",
            "Google invitation/unlink lifecycle",
            "Existing sheet UI parity",
            "Multi-step onboarding with all side effects",
        ],
        "decision": "Keep FEATURE_AGENT_V2 disabled by default; retain Tier B and old endpoints.",
    }
    output = Path(os.getenv("AGENT_V2_SHADOW_OUTPUT", str(tmp_path / "shadow.json")))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n")
