"""Collect invitation details in the current conversation and prepare one reviewed change."""

import re
from fastapi import HTTPException
from aido.storage.database import now, reviews, scoped, require
from aido.workflows.operations import permitted, propose
from aido.observability import telemetry as obs

ROLES = {
    "owner": "owner",
    "hr": "hr_admin",
    "hr admin": "hr_admin",
    "approver": "hr_approver",
    "hr approver": "hr_approver",
    "recruiter": "recruiter",
    "employee": "employee",
    "operation": "operation",
}
START = re.compile(
    r"^(?:(?:please|can you|could you) )?(?:invite|appoint|add|send (?:an? )?invite to) "
    r"(?:(?:a|an|the|new) )*(hr admin|hr approver|approver|owner|hr|recruiter|operation|employee)\b",
    re.I,
)
EMAIL = re.compile(r"[^\s,;<>]+@[^\s,;<>]+\.[^\s,;<>.]+")
CONTROL = {
    "confirm",
    "yes",
    "yes please",
    "ok",
    "okay",
    "confirm as owner",
    "proceed",
    "send",
    "send it",
}
CANCEL = {
    "cancel",
    "stop",
    "never mind",
    "nevermind",
    "cancel invitation",
    "start over",
}


def details(text):
    """Extract a possible name and one email address, returning a correction when ambiguous."""
    text = text.strip(" ,;:.!?")
    matches = EMAIL.findall(text)
    if len(matches) > 1 or ("@" in text and not matches):
        return {}, "Please provide one valid email address."
    parts = {"email": matches[0].lower()} if matches else {}
    name = EMAIL.sub("", text)
    name = re.sub(
        r"\b(?:and )?(?:full name|name|email address|email)(?: is)?\s*[:=]?",
        "",
        name,
        flags=re.I,
    )
    name = " ".join(name.strip(" ,;:<>.-").split())
    if (
        name
        and len(name) <= 100
        and len(name.split()) <= 6
        and all(c.isalpha() or c in " .-'’" for c in name)
    ):
        parts["name"] = name
    return parts, None


@obs.traced("invitation.collect")
def invitation(repo, text, action, last):
    """Return None for ordinary conversation. Only the review endpoint can commit."""
    raw = text.strip()
    command = raw.casefold().rstrip(".!?")
    state = dict(last.get("invite_state") or {})
    if state.get("until", 0) <= now():
        state = {}
    match = START.match(raw)
    if match and match[1].lower() == "employee" and not command.startswith("invite"):
        return None
    if action == "configure_company" and repo.a["role"] == "super_admin":
        company = repo.cfg["company"]["name"]
        return (
            f"You're configuring {company}. To invite its owner, send their name and email. You can also tell me which company setting to change.",
            [],
            {"configure": True, "until": now() + 900},
        )
    if state.pop("configure", False):
        if not match and "@" in raw and not action and details(raw)[0].get("name"):
            state["role"] = "owner"
        else:
            state = {}
    if (
        not state
        and command in CONTROL | CANCEL
        and any(card.get("type") == "action_proposal" for card in last.get("data", []))
    ):
        return ("Use Confirm or Cancel on the review card above.", [], {})
    if not state and not match:
        return None
    if not match and command in {"show me", "show it", "show me again"}:
        if state.get("token"):
            return ("The invitation is ready to review above.", [], state)
        return (
            "I still need "
            + (
                "the email address."
                if state.get("name")
                else "the name." if state.get("email") else "the name and email."
            ),
            [],
            state,
        )
    if not match and (
        action
        or re.match(
            r"^(?:open|show|list|view|configure|upload|help|what|how|why|who|create|review)\b",
            command,
        )
    ):
        return None
    role = ROLES[match[1].lower()] if match else state["role"]
    operation = "invite." + role
    require(permitted(repo, operation), "You cannot invite this role.")
    if role != state.get("role"):
        state = {}
    state.update(role=role, until=now() + 900)
    label = {"hr_admin": "HR admin", "hr_approver": "HR approver"}.get(role, role)
    token = state.get("token")
    if token:
        status = repo.c.scalar(
            reviews.select()
            .with_only_columns(reviews.c.status)
            .where(
                scoped(reviews, repo.a),
                reviews.c.id == token,
                reviews.c.expires > now(),
            )
        )
        if status != "pending":
            if match:
                state = {"role": role, "until": now() + 900}
            elif command in CONTROL:
                return (
                    (
                        "This invitation was already confirmed."
                        if status == "completed"
                        else "That review is closed."
                    ),
                    [],
                    {},
                )
            else:
                return None
            token = None
    if command in CANCEL and not token:
        return ("Invitation draft discarded.", [], {})
    reply = raw[match.end() :] if match else raw
    parts, error = details(reply) if command not in CONTROL | CANCEL else ({}, None)
    if error:
        return (error, [], state)
    if (
        token
        and not match
        and "name" in parts
        and "email" not in parts
        and not re.match(r"^(?:full )?name\b", command)
    ):
        return (
            "To change the recipient, send their name and email together. Otherwise use the review card above.",
            [],
            state,
        )
    if token:
        if not parts or all(state.get(k) == v for k, v in parts.items()):
            return ("Use Confirm or Cancel on the invitation card above.", [], state)
        require(
            repo.c.execute(
                reviews.update()
                .where(
                    scoped(reviews, repo.a),
                    reviews.c.id == token,
                    reviews.c.status == "pending",
                )
                .values(status="cancelled")
            ).rowcount
            == 1,
            "Review changed.",
            409,
        )
        state.pop("token")
        if match:
            state = {"role": role, "until": now() + 900}
    state.update(parts)
    name, email = state.get("name"), state.get("email")
    if not name and not email:
        return (f"What’s the {label}’s name and email?", [], state)
    if not name:
        return (f"What name should I use for {email}?", [], state)
    if not email:
        return (f"What’s {name}’s email?", [], state)
    try:
        card = propose(
            repo.db, repo.c, repo.a, operation, dict(name=name, email=email)
        )["ui"]
    except HTTPException as exc:
        return (str(exc.detail), [], {} if exc.status_code != 422 else state)
    state.update(token=card["token"], until=card["expires"])
    card["invite"] = {"name": name, "email": email, "role": label}
    return (
        f"Review {name}’s invitation for {repo.cfg['company']['name']}.",
        [card],
        state,
    )
