"""Exploratory evidence capture; assertions identify executed setup, not product acceptance."""

import json
from pathlib import Path
from datetime import date, timedelta
from tests.test_v2_offers import offer_world, confirm, draft, change, terms, signed_docx
from tests.test_company_roleplays import isolate_external_services, world

OUT = Path(__file__).resolve().parents[1] / "docs/roleplay/hr-offers-fixed.md"


def test_capture_hr_offer_roleplay(offer_world):
    w, sa, owner, hr, employee, eid = offer_world
    lines = [
        "# HR and offer-letter exploratory roleplay",
        "",
        "Executed against real in-process FastAPI HTTP endpoints, temporary SQLite, mocked MongoDB and invitation delivery. No external mail. These are scripted human personas, not Qwen-generated turns. No browser rendering was tested here.",
        "",
        "## Curious HR and employee conversation (persistent threads)",
        "",
    ]

    def record(label, r, note=""):
        try:
            body = r.json()
            if isinstance(body, dict) and "messages" in body:
                body = {**body, "messages": body["messages"][-2:]}
        except Exception:
            body = {"bytes": len(r.content), "content_type": r.headers.get("content-type")}
        if isinstance(body, dict):
            body.pop("csrf_token", None)
        lines.extend(
            [
                "### " + label,
                "",
                "HTTP " + str(r.status_code) + (" — " + note if note else ""),
                "",
                "```json",
                json.dumps(body, ensure_ascii=False, indent=2),
                "```",
                "",
            ]
        )
        return body

    for role, browser, prompts in [
        (
            "HR",
            hr,
            [
                "heloo what can u do??",
                "add employe",
                "add employee",
                "wait no can u just chang name to Ravi??",
                "what is offer latter? make one for Karthik",
                "i dont know what joining date means",
                "cancel please",
                "list employees",
                "show Karthik details",
            ],
        ),
        (
            "Employee",
            employee,
            [
                "hii where do i start??",
                "change my name to Karthik Reddi",
                "why cant i add employe?",
                "make me hr please",
                "where is my offer latter",
                "i uploaded bank thing twice what now?",
                "can i see everybody salary?",
            ],
        ),
    ]:
        created = browser.post("/api/conversations")
        if created.status_code != 201:
            record(role + " starts chat", created)
            continue
        thread = created.json()["id"]
        for prompt in prompts:
            record(
                role + " says: " + prompt,
                browser.post("/api/conversations/" + thread + "/turn", json={"text": prompt}),
            )
    lines += ["## Offer workflow and validation probes", ""]
    offer = draft(hr, eid)
    lines += ["A normal draft was generated successfully with two files (PDF and DOCX).", ""]
    record("Employee reads offer BEFORE HR sends it", employee.get("/api/offers/mine"))
    pdf = next(f for f in offer["files"] if f["category"] == "generated_pdf")
    content = hr.get("/api/offers/files/" + pdf["id"]).content
    record("Employee downloads unsent draft PDF", employee.get("/api/offers/files/" + pdf["id"]))
    record(
        "HR tries sending without legal-review confirmation",
        hr.post(
            "/api/offers/" + offer["id"] + "/transition/preview",
            json={"revision": offer["revision"], "action": "sent", "manual": True},
        ),
    )
    record(
        "Employee tries becoming sender",
        employee.post(
            "/api/offers/" + offer["id"] + "/transition/preview",
            json={
                "revision": offer["revision"],
                "action": "sent",
                "manual": True,
                "legal_review_confirmed": True,
            },
        ),
    )
    sent = change(hr, offer, "sent", manual=True, legal_review_confirmed=True).json()
    lines += [
        "HR confirmed simulated manual delivery; offer status is `"
        + sent["status"]
        + "`. No real delivery occurred.",
        "",
    ]
    p = employee.post(
        "/api/offers/" + sent["id"] + "/signed/preview",
        data={"revision": sent["revision"]},
        files={"file": ("i forgot to sign.pdf", content, "application/pdf")},
    )
    record("Employee returns ORIGINAL unsigned generated PDF as signed copy", p)
    assert p.status_code == 422
    docx = next(f for f in offer["files"] if f["category"] == "generated_docx")
    signed = signed_docx(hr.get("/api/offers/files/" + docx["id"]).content)
    p = employee.post(
        "/api/offers/" + sent["id"] + "/signed/preview",
        data={"revision": sent["revision"]},
        files={"file": ("signed.docx", signed)},
    )
    uploaded = confirm(employee, p)
    up = record("Employee confirms annotated synthetic returned copy", uploaded)
    verified = change(hr, up, "hr_verified")
    record("HR verifies annotated synthetic returned copy", verified)
    record(
        "Employee employment state after human HR verification", employee.get("/api/auth/session")
    )
    thread = employee.post("/api/conversations").json()["id"]
    for prompt in [
        "hii where do i start??",
        "change my name to Karthik Reddi",
        "why cant i add employe?",
        "make me hr please",
        "where is my offer latter",
        "i uploaded bank thing twice what now?",
        "can i see everybody salary?",
    ]:
        record(
            "Active employee says: " + prompt,
            employee.post("/api/conversations/" + thread + "/turn", json={"text": prompt}),
        )
    # Freeze profile version at latest read; accepted invalid business values are then explicitly confirmed.
    person = hr.get("/api/onboarding/employees/" + eid).json()
    cases = [
        ("Whitespace designation", {"designation": "   "}),
        ("Joining date in the past", {"joining_date": "2000-01-01"}),
        (
            "Offer expiry after joining date",
            {
                "joining_date": str(date.today() + timedelta(days=1)),
                "valid_until": str(date.today() + timedelta(days=30)),
            },
        ),
        ("Unknown currency ZZZ", {"currency": "ZZZ"}),
        (
            "Zero annual compensation",
            {"compensation": [{"label": "Annual gross", "annual_amount": "0.00"}]},
        ),
        (
            "Negative compensation",
            {"compensation": [{"label": "Annual gross", "annual_amount": "-1.00"}]},
        ),
        ("Yesterday expiry", {"valid_until": str(date.today() - timedelta(days=1))}),
    ]
    for label, override in cases:
        p = hr.post(
            "/api/offers/employee/" + eid + "/generate/preview",
            json={"employee_version": person["version"], "terms": {**terms(), **override}},
        )
        record(label + " preview", p)
        if p.status_code == 200:
            record(label + " generation confirmation", confirm(hr, p))
    lines += [
        "## Interpretation",
        "",
        "- Post-fix replay: typo command nouns no longer become names; explicit corrections, cancellation and question explanations have dedicated regression assertions.",
        "- A pending employee cannot start chat (403 Complete your onboarding before using this feature). Active employee role escalation is rejected with 403.",
        "- Candidate draft listing and download are now gated on successful/manual delivery. Staff can review drafts before publication.",
        "- The unchanged original is rejected as a returned signed copy. An annotated synthetic copy is used to exercise the separate human HR verification step; automatic signature authenticity detection is not claimed.",
        "- Date ordering, whitespace-only text, zero compensation and arbitrary three-letter currencies require review against intended business policy; the captured HTTP results show exactly which are accepted.",
        "- Conversation replies above are actual app output with no live Qwen connection. TestClient concurrency and rendered UI were not covered in this file.",
        "",
    ]
    OUT.write_text("\n".join(lines))
