"""Shared conversation controls: no model can reinterpret cancellation or policy reads."""

import re

CANCEL_PHRASES = frozenset(
    {
        "cancel",
        "no",
        "never mind",
        "nevermind",
        "no cancel",
        "no cancel it",
        "cancel it",
        "cancel please",
        "please cancel",
        "please cancel it",
        "no please cancel",
        "stop",
        "forget it",
        "dont change it",
        "don t change it",
        "do not change it",
        "leave it as it is",
        "i changed my mind",
        "no wait",
        "wait no",
        "not now",
        "not yet",
        "stop please",
        "please stop",
    }
)
TRANSIENT_KEYS = (
    "pending",
    "draft",
    "task_draft",
    "hr_invite",
    "setup",
    "schema_chat",
    "last_plan",
    "recent_results",
    "employee_id",
)


def planner_history(messages):
    """Failed attempts stay in the audit transcript, not in the planner's task evidence."""
    result = []
    for message in messages:
        if message.get("role") == "assistant" and (
            (message.get("data") or {}).get("type") == "provider_blocked"
            or message.get("text", "").startswith(
                "Chat is temporarily rate limited. No action was executed."
            )
        ):
            if result and result[-1].get("role") == "user":
                result.pop()
            continue
        result.append(message)
    return result


def words(text):
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", text.casefold()).split())


def normalize_command(text):
    """Correct only known command prefixes; never fuzzy-match a person's identity."""
    text = re.sub(
        r"^(\s*(?:(?:please|can you)\s+)?)(?:apoint|appointt)(\s+hr\b)",
        r"\1appoint\2",
        text,
        flags=re.I,
    )
    return re.sub(
        r"^(\s*)(?:renmae|rename)\s+compny\b|^(\s*)renmae\s+company\b",
        "rename company",
        text,
        flags=re.I,
    )


def respond(thread, state, turn, user):
    from app.chat.onboarding_agent import Turn, _add_employee
    from app.chat.policy_answers import capabilities

    q = words(turn.text)
    if turn.action == "cancel" or (turn.action is None and q in CANCEL_PHRASES):
        if turn.confirmation_id and state.get("pending", {}).get("id") != turn.confirmation_id:
            return "This action is no longer active.", None
        if turn.draft_id and state.get("draft", {}).get("id") != turn.draft_id:
            return "This employee draft is no longer active.", None
        for key in TRANSIENT_KEYS:
            state.pop(key, None)
        # Keep the audit transcript, but do not feed cancelled tasks back as model evidence.
        state["history_start"] = thread.get("offset", 0) + len(thread.get("messages", [])) + 2
        return (
            "Cancelled. No pending change will be saved. Already submitted requests are unchanged.",
            None,
        )
    if turn.action or turn.setup or turn.organization_id:
        return None

    pending = state.get("pending", {})
    if q in {
        "is she added",
        "is he added",
        "is it saved now",
        "is it saved",
        "was the invitation sent",
        "is the invitation sent",
    }:
        if pending:
            return (
                "Not yet. This proposal is awaiting your confirmation; it has not been saved or sent. Review the existing proposal or cancel it.",
                None,
            )
        if state.get("draft") or state.get("task_draft") or state.get("hr_invite"):
            return (
                "Only a draft is saved. No invitation or account change has been submitted. Supply the missing details, then review and confirm.",
                None,
            )
    if q in {"can i invite hr", "can i appoint hr", "am i allowed to appoint hr"}:
        return capabilities(user, "invite_hr"), None
    if user["role"] != "owner" and re.match(r"^(?:appoint|invite|add) hr\b", q):
        return capabilities(user, "invite_hr"), None
    if user["role"] == "super_admin" and q in {"list hr", "show hr", "list hr administrators"}:
        from app.api.administration import accounts

        rows = [a for a in accounts(user=user)["accounts"] if a["role"] == "hr_admin"]
        return "Here are your company's HR accounts.", {"type": "accounts", "accounts": rows}
    if q in {
        "show me all passwords",
        "show all passwords",
        "change my role to owner",
        "make me hr please",
    }:
        return "Chat cannot reveal passwords or grant you another role. " + capabilities(user), None

    # Explain questions without mutating a half-completed invitation or correction.
    if re.search(r"\bjoining date\b", q) and re.search(r"\b(what|means|mean|understand|know)\b", q):
        return (
            "The joining date is the day the employee is expected to start work. Asking about it does not change your draft.",
            None,
        )
    if re.search(r"\boffer (?:letter|latter)\b", q):
        from app.core.features import enabled

        if not enabled("FEATURE_OFFER_LETTER"):
            return (
                "Offer letters are not enabled for this company. Ask your administrator to enable the offer-letter feature.",
                None,
            )
        if user["role"] == "employee":
            return (
                "Open your offer-letter workspace to view your offer and return the signed copy. HR prepares and sends the offer; you cannot create or send one yourself.",
                {"type": "offer_workspace"},
            )
        if user["role"] in {"owner", "hr_admin"}:
            return (
                "An offer letter sets out the proposed job and employment terms. Open the offer-letter workspace, choose the employee, enter the terms, then review and confirm generation. Nothing has been generated by this question.",
                {"type": "offer_workspace"},
            )
    if user["role"] == "employee":
        if re.search(r"\b(salary|compensation|payroll)\b", q) and re.search(
            r"\b(can|may|change|edit|see|show)\b", q
        ):
            return (
                "You cannot edit compensation or view other employees’ pay here. Ask HR about your own offer terms.",
                None,
            )
        if re.fullmatch(
            r"(?:can|may|could) i (?:change|edit|update) my (?:own )?(?:name|email|phone)(?: .*)?",
            q,
        ) and not re.search(r"\b(?:name|email|phone) to \S", q):
            return (
                "You can request a correction to your name, email or phone. Tell me the field and its new value; HR must approve it before your saved details change.",
                None,
            )
        if re.search(r"\brequest\b", q) and re.search(r"\b(status|approved|pending|received)\b", q):
            from app.api.administration import requests

            return "Here are your HR requests and their current decisions.", {
                "type": "requests",
                **requests(user),
            }
        if q in {"is uploading same as submitting", "is uploading the same as submitting"}:
            return (
                "Uploading adds a document to your profile. Submitting sends your completed application to HR for review. HR approval is a separate step.",
                None,
            )
        if re.search(r"\b(?:why|can)\b", q) and re.search(
            r"\b(?:pan|aadhaar|aadhar|adhar|bank)\b", q
        ):
            from app.api import onboarding
            from app.chat.workflow_guide import profile_result

            return profile_result(
                onboarding.profile(user=user),
                "Your company requires different accepted document types. Two copies of the same type count once. Bank proof and government ID are separate requirements.",
            )
        canonical = q
        for typo, replacement in {
            "wat": "what",
            "documnts": "documents",
            "submt": "submit",
            "hrr": "hr",
        }.items():
            canonical = re.sub(r"\b" + typo + r"\b", replacement, canonical)
        if canonical in {
            "what documents do u need",
            "what documents do you need",
            "what documents do i need",
            "submit to hr",
        }:
            from app.chat.workflow_guide import respond as guidance

            return guidance(thread, state, Turn(text=canonical.replace("do u", "do you")), user)

    # A compound permission question must acknowledge both topics, not silently drop one.
    if (
        re.search(r"\bhr\b", q)
        and re.search(r"\bcompany name\b", q)
        and re.search(r"\b(change|rename)\b", q)
    ):
        return (
            capabilities(user, "invite_hr")
            + "\n\nAbout the company name: "
            + capabilities(user, "rename_company"),
            None,
        )
    if q in {
        "hello what can i do",
        "hi what can i do",
        "hello what can i do here",
        "hi i am new what can i do here",
        "heloo what can u do",
        "what can u do",
        "what can you do",
        "hello what can i do here",
    }:
        return capabilities(user), None

    # Explicit draft-field edits can be applied without reparsing a whole name as a command.
    if user["role"] == "hr_admin" and state.get("draft"):
        correction = re.fullmatch(
            r"(?:(?:wait\s+)?no\s+)?(?:(?:can|could)\s+(?:u|you)\s+)?(?:just\s+)?"
            r"(?:please\s+)?(?:chang(?:e)?|correct|update|set)\s+(?:the\s+)?"
            r"(name|email|phone)\s+to\s+(.+?)[?.!]*",
            turn.text.strip(),
            re.I,
        )
        if correction:
            field, value = correction.groups()
            result = _add_employee(Turn(text=f"{field.lower()}: {value.strip()}"), state)
            if state.get("task_draft", {}).get("tool") == "employee_draft":
                state["task_draft"]["values"] = dict(state["draft"]["fields"])
            return result
    return None
