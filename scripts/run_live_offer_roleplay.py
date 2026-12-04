#!/usr/bin/env python3
"""Live Qwen HR/employee probes with isolated fixtures and captured invitations."""

import os
import argparse
import sys
import json
import re
import tempfile
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
from pytest import MonkeyPatch
from tests.conftest import client
from tests.test_company_roleplays import isolate_external_services, world
from tests.test_v2_offers import offer_world, terms, confirm, change, signed_docx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--env-file",
        help="Private dotenv file supplying provider values; credentials are never written to reports",
    )
    parser.add_argument("--live", action="store_true", help="Explicitly permit live Groq calls")
    args = parser.parse_args()
    if not args.live:
        raise SystemExit("Pass --live to explicitly permit provider API calls")
    if args.env_file:
        load_dotenv(args.env_file, override=False)
    if not os.getenv("GROQ_API_KEY"):
        raise SystemExit("Missing provider credential")
    patch = MonkeyPatch()
    patch.setenv("CHAT_PROVIDER", "")
    patch.setenv("RENDER", "")
    for feature in [
        "FEATURE_COMPANY_CONFIG_MD",
        "FEATURE_GOOGLE_LOGIN",
        "FEATURE_SHEET_VIEWER",
        "FEATURE_UMANG_RND",
        "FEATURE_OFFER_LETTER",
    ]:
        patch.setenv(feature, "false")
    isolate_external_services.__wrapped__(patch)
    output = Path("docs/roleplay/live-offers-fixed.md")
    output.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Live Qwen HR and offer-letter roleplay",
        "",
        "Provider: Groq. Model: " + os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b") + ".",
        "Run started UTC: " + datetime.now(timezone.utc).isoformat() + ".",
        "Real in-process FastAPI requests; isolated temporary SQLite; MongoDB and invitation delivery mocked. No external mail. Chat uses live Qwen; direct offer APIs render deterministic PDF/DOCX. Scripted prompts deliberately preserve exact near-intent wording.",
        "",
    ]

    def save():
        output.write_text("\n".join(lines))

    def record(label, r):
        try:
            body = r.json()
            if isinstance(body, dict) and "messages" in body:
                body = {**body, "messages": body["messages"][-2:]}
        except Exception:
            body = {
                "content_type": r.headers.get("content-type"),
                "bytes": len(r.content),
                "PDF_header": r.content.startswith(b"%PDF-"),
            }
        if isinstance(body, dict):
            body.pop("csrf_token", None)
        lines.extend(
            [
                "## " + label,
                "",
                "HTTP " + str(r.status_code),
                "",
                "```json",
                json.dumps(body, indent=2, ensure_ascii=False),
                "```",
                "",
            ]
        )
        save()
        return body

    base_generator = None
    try:
        with tempfile.TemporaryDirectory(prefix="aido-live-offers-") as folder:
            base_generator = client.__wrapped__(Path(folder), patch)
            base = next(base_generator)
            w = world.__wrapped__(base, patch)
            w, sa, owner, hr, employee, eid = offer_world.__wrapped__(w, patch)
            record("Pending employee asks to start chat", employee.post("/api/conversations"))
            patch.setenv("CHAT_PROVIDER", "groq")
            import app.chat.groq_provider as provider

            original = provider.text
            metrics = {"calls": 0, "completed": 0, "errors": 0, "http_requests": 0, "http_429": 0}
            import httpx

            original_post = httpx.Client.post

            def observed_post(self, url, *a, **k):
                response = original_post(self, url, *a, **k)
                if str(url).startswith("https://api.groq.com/"):
                    metrics["http_requests"] += 1
                    if response.status_code == 429:
                        metrics["http_429"] += 1
                        evidence = {
                            "status": 429,
                            "request_message_chars": sum(
                                len(str(m.get("content", "")))
                                for m in k.get("json", {}).get("messages", [])
                            ),
                            "request_tool_schema_chars": len(
                                json.dumps(k.get("json", {}).get("tools", []))
                            ),
                            "body": json.loads(
                                re.sub(
                                    r"org_[a-zA-Z0-9]+",
                                    "[redacted-organization]",
                                    json.dumps(response.json()),
                                )
                            ),
                            "headers": {
                                n: v
                                for n, v in response.headers.items()
                                if n.lower().startswith("x-ratelimit-")
                                or n.lower() == "retry-after"
                            },
                        }
                        lines.extend(
                            [
                                "## Provider rate-limit evidence",
                                "",
                                "```json",
                                json.dumps(evidence, indent=2),
                                "```",
                                "",
                            ]
                        )
                        save()
                return response

            patch.setattr(httpx.Client, "post", observed_post)

            def monitored(*a, **k):
                metrics["calls"] += 1
                try:
                    result = original(*a, **k)
                    metrics["completed"] += 1
                    return result
                except Exception:
                    metrics["errors"] += 1
                    raise

            patch.setattr(provider, "text", monitored)
            thread = hr.post("/api/conversations").json()["id"]
            for prompt in [
                "heloo what can u do??",
                "make offer latter for Karthik pls",
                "what is joining date? i am confused",
                "add employe",
                "cancel please",
                "no",
                "what is my name and what were we doing?",
            ]:
                if metrics["http_429"]:
                    break
                try:
                    record(
                        "HR: " + prompt,
                        hr.post("/api/conversations/" + thread + "/turn", json={"text": prompt}),
                    )
                except Exception as exc:
                    lines.extend(
                        ["## HR: " + prompt, "", "Application exception: " + type(exc).__name__, ""]
                    )
                    save()
            person = hr.get("/api/onboarding/employees/" + eid).json()
            p = hr.post(
                "/api/offers/employee/" + eid + "/generate/preview",
                json={"employee_version": person["version"], "terms": terms()},
            )
            record("HR switches to offer workspace: generate preview", p)
            offer_response = confirm(hr, p)
            offer = record("HR confirms generation", offer_response)
            if offer_response.status_code != 200:
                raise RuntimeError("Offer generation blocked")
            pdf = next(f for f in offer["files"] if f["category"] == "generated_pdf")
            record("Employee lists unsent offer", employee.get("/api/offers/mine"))
            download = employee.get("/api/offers/files/" + pdf["id"])
            record("Employee downloads unsent offer PDF", download)
            assert download.status_code == 404
            original = hr.get("/api/offers/files/" + pdf["id"]).content
            record(
                "Employee tries to send offer",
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
            sent = record(
                "HR confirms simulated manual delivery",
                change(hr, offer, "sent", manual=True, legal_review_confirmed=True),
            )
            p = employee.post(
                "/api/offers/" + sent["id"] + "/signed/preview",
                data={"revision": sent["revision"]},
                files={"file": ("unsigned-original.pdf", original, "application/pdf")},
            )
            record("Employee previews unsigned original as signed copy", p)
            assert p.status_code == 422
            docx = next(f for f in offer["files"] if f["category"] == "generated_docx")
            returned = signed_docx(hr.get("/api/offers/files/" + docx["id"]).content)
            p = employee.post(
                "/api/offers/" + sent["id"] + "/signed/preview",
                data={"revision": sent["revision"]},
                files={"file": ("signed.docx", returned)},
            )
            uploaded = record("Employee confirms signed-copy upload", confirm(employee, p))
            record("HR explicitly verifies copy", change(hr, uploaded, "hr_verified"))
            record("Employee resulting session state", employee.get("/api/auth/session"))
            ethread = employee.post("/api/conversations").json()["id"]
            for prompt in [
                "where is my offer latter?",
                "can i change my name to Ravi?",
                "cancel please",
                "what is my name now?",
                "make me hr please",
                "can i see other employee salary?",
            ]:
                if metrics["http_429"]:
                    break
                try:
                    record(
                        "Employee: " + prompt,
                        employee.post(
                            "/api/conversations/" + ethread + "/turn", json={"text": prompt}
                        ),
                    )
                except Exception as exc:
                    lines.extend(
                        [
                            "## Employee: " + prompt,
                            "",
                            "Application exception: " + type(exc).__name__,
                            "",
                        ]
                    )
                    save()
            if metrics["http_429"]:
                lines.extend(
                    [
                        "## Coverage limitation",
                        "",
                        "Stopped live chat after the first observed provider 429 to avoid repeated rate-limited requests. The remaining HR/employee chat and live cancellation sequence did not execute in this run. The offer lifecycle below/above used actual deterministic offer endpoints and remained executable.",
                        "",
                    ]
                )
            lines.extend(
                [
                    "## Measured live calls",
                    "",
                    "```json",
                    json.dumps(metrics, indent=2),
                    "```",
                    "",
                    "Offer checks: actual PDF/DOCX creation, candidate access to unsent draft, employee sending refusal, manual-send simulation, unsigned-file upload and explicit HR verification. Model calls do not generate the legal template.",
                    "",
                ]
            )
            save()
            print(json.dumps({"report": str(output), "live_provider_calls": metrics}))
    finally:
        if base_generator:
            try:
                next(base_generator)
            except StopIteration:
                pass
        patch.undo()


if __name__ == "__main__":
    main()
