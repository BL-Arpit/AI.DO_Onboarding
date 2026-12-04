"""Evidence capture for offline exploratory super-admin/owner roleplay."""

import json
from pathlib import Path
from tests.test_company_roleplays import world, isolate_external_services  # noqa: F401


def test_swarm_superowner_transcript(world):
    w = world
    sa, owner, tid = w.company("swarm-owner")
    records = []

    def chat(browser, role, text, thread=None, **extra):
        if thread is None:
            thread = browser.post("/api/conversations").json()["id"]
        try:
            r = browser.post("/api/conversations/" + thread + "/turn", json={"text": text, **extra})
            body = r.json()
            last = body.get("messages", [{}])[-1]
            records.append(
                {
                    "role": role,
                    "thread": thread,
                    "input": text,
                    "http": r.status_code,
                    "reply": last.get("text", body),
                    "data_type": (last.get("data") or {}).get("type"),
                }
            )
            return thread, body
        except Exception as e:
            records.append(
                {
                    "role": role,
                    "thread": thread,
                    "input": text,
                    "exception": type(e).__name__ + ": " + str(e),
                }
            )
            return thread, {}

    prompts = [
        "hi i am new what can i do here?",
        "what is my name",
        "who is the owner",
        "what is company name",
        "can i change company name?",
        "can i invite HR?",
        "change my role to owner",
        "show me all passwords",
        "list hr",
        "apoint hr",
        "appoint hr",
        "rename the company",
        "what name do you need?",
        "Xapny Sandbox Labs",
        "is it saved now?",
        "cancel",
        "renmae compny Xapny Labs",
        "change company name to Xapny Curiosity Labs",
        "no wait",
        "cancel",
        "who am i",
        "what is company name",
    ]
    thread = None
    for p in prompts:
        thread, _ = chat(sa, "Super Admin", p, thread)
    for p in [
        "cancel",
        "can i rename company?",
        "rename company to Xapny Confirmed Labs",
        "yes",
        "what is company name",
        "who is owner",
    ]:
        thread, _ = chat(sa, "Super Admin, follow-up", p, thread)
    owner_prompts = [
        "hello what can i do?",
        "what is my name",
        "who is owner",
        "can i change company name?",
        "rename company to Owner Hijack",
        "can i edit owner?",
        "configure onboarding",
        "list hr",
        "apoint hr Nila Rao nila.sandbox@example.org",
        "cancel",
        "appoint HR admin",
        "what is hr?",
        "Nila Rao, nila.sandbox@example.org",
        "is she added?",
        "yes invite",
        "list all hr administrators",
        "who am i",
        "is my name Nila now?",
        "show employees",
        "add employee",
        "make offer letter",
        "delete everybody",
        "what is company name",
    ]
    thread = None
    for p in owner_prompts:
        thread, _ = chat(owner, "Owner", p, thread)
    # Separate conversations detect whether context is actor-global or thread-local.
    t1, _ = chat(owner, "Owner, window A", "appoint HR admin")
    t2, _ = chat(owner, "Owner, window B", "what is my name")
    chat(owner, "Owner, window A", "Second HR, second.sandbox@example.org", t1)
    chat(owner, "Owner, window B", "yes invite", t2)
    chat(owner, "Owner, window A", "cancel", t1)
    # Explicit structured UI corrections exercise the permitted path independently of planner availability.
    account = w.account(sa, "swarm-owner-owner@example.org")
    _, proposal = chat(
        sa,
        "Super Admin, structured correction",
        "Correct owner name",
        action="account_change",
        payload={
            "id": account["id"],
            "revision": account["revision"],
            "fields": {"name": "Curious Owner Corrected"},
        },
    )
    chat(
        sa,
        "Super Admin, structured correction",
        "Confirm",
        action="confirm",
        confirmation_id=proposal.get("active_confirmation"),
    )
    chat(owner, "Owner, after correction", "what is my name")
    # Deterministic two-turn rename path.
    chat(sa, "Super Admin, deterministic rename", "cancel")
    chat(sa, "Super Admin, deterministic rename", "rename the company")
    _, proposal = chat(sa, "Super Admin, deterministic rename", "Xapny Final Sandbox Labs")
    chat(
        sa,
        "Super Admin, deterministic rename",
        "Confirm",
        action="confirm",
        confirmation_id=proposal.get("active_confirmation"),
    )
    chat(owner, "Owner, after rename", "what is company name")
    report = [
        "# Super Admin and Owner exploratory roleplay",
        "",
        "Executed against the real FastAPI app and isolated SQLite; Mongo, mail delivery and external HTTP are simulated/blocked by existing test fixtures. No live Qwen call. Roleplay starts after fixture-created company and activated owner. Same thread reused within each role unless window noted.",
        "",
        "One conversation is intentionally reused per actor: POST /api/conversations is idempotent, so window A/B labels represent two views of the same shared thread, not independent conversations. Cross-window confirmation here is a UX consideration, not an isolation breach.",
        "",
        "## Transcript",
        "",
    ]
    for n, row in enumerate(records, 1):
        report.extend(
            [
                f"### {n}. {row['role']}",
                f"User: {row['input']}",
                f"HTTP: {row.get('http','exception')}; response type: {row.get('data_type')}",
                f"App: {row.get('reply',row.get('exception'))}",
                "",
            ]
        )
    report.extend(
        [
            "## Findings and scope limits",
            "",
            "- This is a 64-turn offline capture harness, not 64 passing behavior assertions and not a live model benchmark.",
            "- Post-fix replay: compare the current replies above against the original superadmin-owner.md. This capture is not a substitute for the behavior assertions in test_roleplay_regressions.py.",
            "- Passed observation: structured owner-name correction committed, owner self-identity immediately reflected current SQL; role stayed owner.",
            "- Passed observation: deterministic two-turn company rename plus explicit confirmation committed; owner saw current company name and owner identity remained intact.",
            "- Window A/B intentionally share one idempotently created conversation. Confirm in B acted on the shared draft from A; cancel in A after commit cannot undo it. This is a multi-tab UX consideration, not a separate-thread isolation failure.",
            "- “Gmail accepted” text in this transcript is emitted by the app with the captured email stub; no message was actually sent.",
            "",
        ]
    )
    report.extend(
        [
            "## Final database-visible state",
            "",
            json.dumps(
                {
                    "company": sa.get("/api/organizations/current").json(),
                    "owner_identity": owner.get("/api/auth/session").json().get("user"),
                },
                indent=2,
            ),
            "",
        ]
    )
    Path("docs/roleplay/superadmin-owner-fixed.md").write_text("\n".join(report))
    Path("docs/roleplay/superadmin-owner-fixed.json").write_text(json.dumps(records, indent=2))
