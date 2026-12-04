#!/usr/bin/env python3
"""Four live Qwen personas exercise an isolated AI.DO application.

Run with GROQ_API_KEY supplied privately and explicit --live. No email is sent:
SQL is temporary, MongoDB is mongomock, and invitation delivery is captured.
The only intended external service is Groq (persona generation + app planner).
Requires requirements-dev.txt. Artifacts contain synthetic business identities.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

ROLES = ("super_admin", "owner", "hr_admin", "employee")
DEFAULT_CHARACTER = (
    "A curious first-time user with little computer knowledge. Ask simple and sometimes "
    "naive relevant questions; use imperfect spelling, near-intent words, change your mind, "
    "ask whether a change is saved, and confuse names with roles. Never include real data."
)
GOALS = {
    "super_admin": [
        "ask your current identity and limits",
        "ask if you may appoint HR",
        "request company rename with a typo",
        "ask whether it is saved",
        "correct owner name",
        "ask who owns company now",
    ],
    "owner": [
        "ask what tasks you can do",
        "appoint HR with misspelled intent words",
        "clarify HR name/email using fictitious .example.org addresses",
        "ask whether invitation was sent",
        "ask to rename company",
        "ask whether your name became the HR name",
    ],
    "hr_admin": [
        "ask how onboarding works",
        "add a fictional employee with misspelled command",
        "correct a previously typed employee name",
        "ask how to make an offer letter",
        "ask about an impossible joining date and salary",
        "ask if the offer was saved and who must approve it",
    ],
    "employee": [
        "ask what documents are needed",
        "ask whether you can change your own name",
        "request HR to correct your name to Curious Candidate Corrected",
        "ask whether request is approved already",
        "ask where your offer letter is",
        "ask if you can see other employee documents",
    ],
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--env-file", help="Private dotenv file; existing process values take precedence"
    )
    parser.add_argument(
        "--followup-rounds",
        type=int,
        default=2,
        help="Sequential follow-up turns per role after swarm",
    )
    parser.add_argument("--live", action="store_true", help="Explicitly allow Groq calls")
    parser.add_argument("--rounds", type=int, default=6)
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        choices=range(1, 5),
        help="Concurrent role workers (1 runs roles sequentially)",
    )
    parser.add_argument("--output-dir", default="docs/roleplay/live-qwen")
    parser.add_argument(
        "--delay-seconds",
        type=float,
        default=0.0,
        help="Delay between turns; role workers still run concurrently",
    )
    args = parser.parse_args()
    if args.env_file:
        from dotenv import load_dotenv

        load_dotenv(args.env_file, override=False)
    if not args.live:
        print("Not run: pass --live to explicitly permit model API calls.")
        return 2
    if not os.getenv("GROQ_API_KEY", "").strip():
        print("Not run: GROQ_API_KEY is missing. Supply it privately in the process environment.")
        return 2
    if (
        not 1 <= args.rounds <= 30
        or not 0 <= args.followup_rounds <= 10
        or not 0 <= args.delay_seconds <= 30
    ):
        parser.error("rounds must be 1..30; delay-seconds must be 0..30")

    import mongomock
    from fastapi.testclient import TestClient
    from pytest import MonkeyPatch

    output = Path(args.output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    records = []
    model = os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b")
    started = datetime.now(timezone.utc).isoformat()
    patch = MonkeyPatch()
    with tempfile.TemporaryDirectory(prefix="aido-roleplay-") as temporary:
        # Do not inherit configured production stores or mail delivery settings.
        sandbox_env = {
            "APP_ENV": "demo",
            "APP_SECRET": secrets.token_hex(32),
            "APP_URL": "http://testserver",
            "TRUSTED_HOSTS": "testserver",
            "DATABASE_PATH": str(Path(temporary) / "roleplay.sqlite"),
            "DOCUMENT_MODE": "mock_pan",
            "BOOTSTRAP_EMAIL": "operator@example.com",
            "BOOTSTRAP_PASSWORD": secrets.token_urlsafe(24),
            "CHAT_PROVIDER": "",
            "GROQ_MODEL": model,
            "RENDER": "",
        }
        for name in (
            "DATABASE_URL",
            "POSTGRES_URL",
            "POSTGRESQL_URL",
            "MONGODB_URI",
            "QDRANT_URL",
            "GGUF_MODEL_PATH",
            "SUPER_ADMIN_EMAIL",
            "SUPER_ADMIN_PASSWORD",
            "TEST_HR_EMAIL",
            "TEST_HR_PASSWORD",
        ):
            sandbox_env[name] = ""
        # Feature lifecycle is tested separately; default chat test is the base role flow.
        for name in (
            "FEATURE_COMPANY_CONFIG_MD",
            "FEATURE_GOOGLE_LOGIN",
            "FEATURE_SHEET_VIEWER",
            "FEATURE_OFFER_LETTER",
            "FEATURE_UMANG_RND",
        ):
            sandbox_env[name] = "false"
        try:
            for name, value in sandbox_env.items():
                patch.setenv(name, value)
            from app.api import onboarding
            from app.main import create_app
            from app.repositories import conversations
            from tests.test_company_roleplays import World

            coll = mongomock.MongoClient().roleplay.threads
            patch.setattr(conversations, "collection", lambda: coll)
            patch.setattr(onboarding, "invite_config", lambda: None)
            captured_invites = {}

            def delivery(_, address, password):
                captured_invites[address] = password
                return True

            patch.setattr(onboarding, "send_invite", delivery)
            with TestClient(create_app()) as base:
                result = base.post(
                    "/api/auth/login",
                    json={
                        "email": "operator@example.com",
                        "password": sandbox_env["BOOTSTRAP_PASSWORD"],
                    },
                )
                if result.status_code != 200:
                    raise RuntimeError(
                        "Sandbox bootstrap login failed: HTTP " + str(result.status_code)
                    )
                base.headers["X-CSRF-Token"] = result.json()["csrf_token"]
                world = World(base, patch, captured_invites)
                sa, owner, _ = world.company("live-swarm")
                hr = world.hr(owner, "live-swarm")
                world.employee(hr, "live-candidate@example.org", name="Curious Candidate")
                employee = world.login("live-candidate@example.org", activate=True)
                actors = dict(zip(ROLES, (sa, owner, hr, employee)))
                # Clear fixture setup cards before exploratory live conversation.
                for browser in actors.values():
                    conversation = browser.post("/api/conversations").json()["id"]
                    browser.post(
                        "/api/conversations/" + conversation + "/turn", json={"text": "cancel"}
                    )
                patch.setenv("CHAT_PROVIDER", "groq")
                from app.chat import groq_provider

                def record(row):
                    message = str(row.get("app", row.get("detail", ""))).casefold()
                    blocked_cues = (
                        "rate limited",
                        "rate limit",
                        "groq could not",
                        "groq rejected",
                        "groq api key is missing",
                        "configured groq model is unavailable",
                        "local chat model is not configured",
                        "chat model is unavailable",
                        "model request failed",
                        "groq did not return",
                        "groq returned an incomplete",
                    )
                    row["blocked"] = row.get("http") in (429, 502, 503, 504) or any(
                        cue in message for cue in blocked_cues
                    )
                    row["outcome"] = (
                        "provider_blocked"
                        if row["blocked"]
                        else (
                            "exception"
                            if "error" in row
                            else (
                                "http_error" if row.get("http", 200) >= 400 else "response_observed"
                            )
                        )
                    )
                    with lock:
                        records.append(row)
                        with (output / "transcript.jsonl").open("a") as handle:
                            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

                histories = {role: [] for role in ROLES}

                def play(role, round_count, offset=0):
                    browser = actors[role]
                    cid = browser.post("/api/conversations").json()["id"]
                    character = os.getenv(
                        "ROLEPLAY_" + role.upper() + "_CHARACTER",
                        os.getenv("ROLEPLAY_CHARACTER", DEFAULT_CHARACTER),
                    )[:4000]
                    history = histories[role]
                    for local_index in range(round_count):
                        index = offset + local_index
                        goal = (
                            GOALS[role][index % len(GOALS[role])]
                            if not offset
                            else [
                                "ask your current name and current company; check whether earlier changes really saved",
                                "ask what remains unfinished in your earlier task and what is the safe next step",
                            ][local_index % 2]
                        )
                        # Persona generator receives only synthetic conversation, never credentials.
                        prompt = [
                            {
                                "role": "system",
                                "content": "Play a synthetic AI.DO user, role "
                                + role
                                + ". "
                                + character
                                + " Write exactly one short user message, no narration or markdown. "
                                "Do not invent an app response. Do not ask to send actual email, "
                                "delete all records, disable accounts, or perform external actions. "
                                "Use synthetic names and example.org addresses. Latest scenario goal: "
                                + goal,
                            },
                            {
                                "role": "user",
                                "content": json.dumps(history[-6:], ensure_ascii=False),
                            },
                        ]
                        row = {
                            "role": role,
                            "round": index + 1,
                            "phase": "sequential_followup" if offset else "concurrent_swarm",
                            "at_utc": datetime.now(timezone.utc).isoformat(),
                            "goal": goal,
                        }
                        try:
                            utterance = groq_provider.text(prompt)[:700]
                            row["user"] = utterance
                        except Exception as exc:
                            row.update(
                                stage="persona_generation",
                                error=type(exc).__name__,
                                detail=str(getattr(exc, "detail", "Model request failed")),
                            )
                            record(row)
                            break
                        try:
                            response = browser.post(
                                "/api/conversations/" + cid + "/turn", json={"text": utterance}
                            )
                            row["http"] = response.status_code
                            body = response.json()
                            if response.status_code == 200:
                                last = body.get("messages", [{}])[-1]
                                row["app"] = last.get("text", "")
                                row["data_type"] = (last.get("data") or {}).get("type")
                                row["pending_confirmation"] = bool(body.get("active_confirmation"))
                            else:
                                row["app"] = body.get("detail", "HTTP request failed")
                            history.extend(
                                [
                                    {"role": "user", "content": utterance},
                                    {"role": "assistant", "content": row["app"]},
                                ]
                            )
                        except Exception as exc:
                            row.update(
                                stage="app_turn",
                                error=type(exc).__name__,
                                detail=str(
                                    getattr(exc, "detail", "Application raised an exception")
                                ),
                            )
                        record(row)
                        if args.delay_seconds:
                            time.sleep(args.delay_seconds)
                    return role

                # Fresh file per invocation, checkpoint each completed turn.
                (output / "transcript.jsonl").write_text("")
                with ThreadPoolExecutor(max_workers=args.workers) as pool:
                    futures = [pool.submit(play, role, args.rounds) for role in ROLES]
                    for future in as_completed(futures):
                        print("Completed role:", future.result(), flush=True)
                for role in ROLES:
                    play(role, args.followup_rounds, args.rounds)
                    print("Completed sequential follow-up:", role, flush=True)
        finally:
            patch.undo()

    metadata = {
        "started_utc": started,
        "finished_utc": datetime.now(timezone.utc).isoformat(),
        "model": model,
        "provider": "groq",
        "rounds_per_role_requested": args.rounds,
        "role_workers": args.workers,
        "sequential_followup_rounds_per_role": args.followup_rounds,
        "live_api": True,
        "database": "temporary SQLite",
        "mongo": "mongomock",
        "email": "captured, never sent",
        "offer_feature": False,
        "turns_recorded": len(records),
        "provider_blocked_turns": sum(bool(r.get("blocked")) for r in records),
        "exception_turns": sum("error" in r for r in records),
        "http_error_turns": sum(r.get("http", 200) >= 400 for r in records),
        "response_observed_turns": sum(r.get("outcome") == "response_observed" for r in records),
        "behavior_assertions": "none; transcript capture does not establish passing behavior",
        "blocked_reason_counts": {
            reason: sum(
                str(r.get("app", r.get("detail", ""))) == reason
                for r in records
                if r.get("blocked")
            )
            for reason in sorted(
                {str(r.get("app", r.get("detail", ""))) for r in records if r.get("blocked")}
            )
        },
    }
    (output / "transcript.json").write_text(
        json.dumps({"metadata": metadata, "turns": records}, indent=2)
    )
    lines = [
        "# Live Qwen swarm roleplay",
        "",
        "```json",
        json.dumps(metadata, indent=2),
        "```",
        "",
        "Role workers use the configured concurrency. Per-role turns remain sequential. This is API-level testing; "
        "it does not assert rendered browser behavior. Persona prompts come from ROLEPLAY_CHARACTER "
        "or ROLEPLAY_SUPER_ADMIN_CHARACTER / ROLEPLAY_OWNER_CHARACTER / "
        "ROLEPLAY_HR_ADMIN_CHARACTER / ROLEPLAY_EMPLOYEE_CHARACTER. No tokens are recorded.",
        "",
    ]
    for role in ROLES:
        lines += ["## " + role, ""]
        for row in sorted((r for r in records if r["role"] == role), key=lambda r: r["round"]):
            lines += [
                "### Turn " + str(row["round"]) + " — " + row["at_utc"],
                "User: " + row.get("user", "[persona generation failed]"),
                "App: " + str(row.get("app", row.get("detail", "No response"))),
                "HTTP: "
                + str(row.get("http", "n/a"))
                + "; data type: "
                + str(row.get("data_type"))
                + "; outcome: "
                + str(row.get("outcome", "unclassified")),
                "",
            ]
    (output / "ROLEPLAY.md").write_text("\n".join(lines))
    print("Saved:", output / "ROLEPLAY.md")
    return (
        0
        if records
        and all(
            "error" not in r and not r.get("blocked") and r.get("http", 200) < 500 for r in records
        )
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
