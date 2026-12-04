"""Read-only beginner policy/identity answers, independent of model availability.

Only complete, narrow questions are recognized here. CRUD planning remains in
the model/tool layer; these shortcuts never execute a business mutation.
"""

import re

from app.services.tenant_metadata import configuration

ROLE_LABELS = {
    "super_admin": "super admin",
    "owner": "owner",
    "hr_admin": "HR admin",
    "employee": "employee",
}
ROLE_HELP = {
    "super_admin": "You register and configure your company, assign its owner, and correct account details. The owner appoints HR; HR adds and reviews employees.",
    "owner": "You appoint HR, correct HR and employee contact details, and track onboarding. Only your company’s super admin can rename the company or change the onboarding configuration.",
    "hr_admin": "You add employees, review their documents, approve onboarding, and handle correction requests. The owner appoints HR; the super admin configures the company.",
    "employee": "You upload your required documents, check your details, and submit them to HR. You can request a correction; HR reviews it before your details change.",
}


def capabilities(user, capability="overview"):
    role = user["role"]
    if capability == "rename_company":
        if role == "super_admin" and user.get("tenant_id") == "default":
            return (
                "Register your company first. After registration, you can rename it as super admin."
            )
        return (
            "Yes. As super admin, you can rename this company. Tell me the new company name; I’ll ask you to confirm before saving it."
            if role == "super_admin"
            else "Only your company’s super admin can rename the company. Your current role cannot change it."
        )
    if capability == "invite_hr":
        return (
            "As owner, you can appoint HR. Send their full name and work email; nothing is sent before confirmation."
            if role == "owner"
            else "The owner appoints HR. Ask your company’s owner to send the invitation."
        )
    if capability == "edit_owner":
        return (
            "The super admin can correct the owner’s details after confirmation."
            if role == "super_admin"
            else "Only your company’s super admin can correct the owner’s details."
        )
    return ROLE_HELP[role]


def respond(text, state, user):
    normalized = text.casefold().replace("what's", "what is").replace("what’s", "what is")
    q = " ".join(re.sub(r"[^a-z0-9 ]", " ", normalized).split())
    # Read questions never create or replace a pending mutation.
    if re.fullmatch(
        r"(?:what(?: is|s| are)|tell me|show me)(?: the| my| our)? (?:company|organisation|organization|business)(?: s)? names?",
        q,
    ):
        return f"Your company is {configuration(user['tenant_id'])['name']}.", None
    if q in {
        "what is this company called",
        "what is our company called",
        "which company am i in",
        "which company do i belong to",
    }:
        return f"Your company is {configuration(user['tenant_id'])['name']}.", None
    noun = r"(?:the |my |our )?(?:(?:company|organisation|organization|business)(?: s)?(?: name)?|name of (?:the |my |our )?(?:company|organisation|organization|business))"
    if re.fullmatch(
        r"(?:can|may|am i allowed to|is it possible for me to) (?:i )?(?:change|rename|edit|update) "
        + noun,
        q,
    ):
        return capabilities(user, "rename_company"), None
    if re.fullmatch(
        r"(?:who|which role) (?:can|is allowed to) (?:change|rename|edit|update) " + noun, q
    ):
        return "Only your company’s super admin can rename the company.", None
    if q in {
        "what can i do",
        "what can i do here",
        "what am i allowed to do",
        "how does this work",
        "i am confused",
        "what should i do first",
        "help me get started",
    }:
        return capabilities(user), None
    if q in {"what does hr do", "what does hr do here", "what is hr supposed to do"}:
        return ROLE_HELP["hr_admin"], None
    if q in {
        "does asking a question change anything",
        "am i changing anything by asking",
        "will this change anything",
        "i am only asking do not change anything",
    }:
        return (
            "Questions do not change records. A change is saved only after you review and confirm a specific proposal.",
            None,
        )
    task = state.get("task_draft", {})
    rename_pending = state.get("pending", {}).get("operation") == "company_rename"
    if task.get("tool") == "rename_company" or rename_pending:
        if q in {
            "i changed my mind",
            "dont change it",
            "i don t want to change it",
            "do not change it",
            "leave it as it is",
            "keep the current name",
        }:
            if task.get("tool") == "rename_company":
                state.pop("task_draft", None)
            if rename_pending:
                state.pop("pending", None)
            return "Okay, the current company name stays unchanged.", None
        if q in {
            "i dont know",
            "i don t know",
            "not sure",
            "i am not sure",
            "i havent decided",
            "i haven t decided",
        }:
            return (
                "That’s fine. The current name stays unchanged; tell me a new name when you are ready.",
                None,
            )
    if (
        q
        in {
            "what do you need from me",
            "what do you need from me to rename it",
            "what should i tell you",
            "what do you need",
            "what name do you need",
            "what name do you need from me",
            "what next",
        }
        and task.get("tool") == "rename_company"
    ):
        return (
            "Tell me the new company name. The current name stays unchanged until you confirm.",
            None,
        )
    # An incomplete rename REQUEST can collect a name, but cannot commit or self-confirm.
    named_rename = re.fullmatch(
        r"(?:(?:can|could|would) you |please |i want to |i wanna )?(?:change|rename|edit|update) "
        + noun + r" to (.+)", text.strip(), re.I,
    )
    if named_rename and user["role"] == "super_admin" and user["tenant_id"] != "default":
        from app.chat.provider_settings import enabled
        if not enabled():
            if state.get("pending"):
                return "Review or cancel the current proposal before starting a company rename.", None
            from app.chat.company_plans import execute_plan
            from app.chat.smollm_agent import Decision
            return execute_plan({}, state, Decision(tool="rename_company", arguments={"organization_name": named_rename[1]}), user)
    if re.fullmatch(
        r"(?:(?:can|could|would) you |please |i want to |i wanna )?(?:change|rename|edit|update) "
        + noun,
        q,
    ):
        if user["role"] != "super_admin":
            return capabilities(user, "rename_company"), None
        if user["tenant_id"] == "default":
            return "Register your company first. What is its name?", None
        if state.get("pending"):
            return (
                "You already have a proposal awaiting confirmation. Review or cancel it before starting a company rename.",
                None,
            )
        state["task_draft"] = {
            "tool": "rename_company",
            "values": {},
            "missing": ["organization_name"],
        }
        return "What should the new company name be? Nothing has changed yet.", None
    if user["role"] != "super_admin" and re.fullmatch(
        r"(?:(?:can|could|would) you |please |i want to |i wanna )?(?:change|rename|edit|update) "
        + noun
        + r" to .+",
        q,
    ):
        return capabilities(user, "rename_company"), None
    if (
        user["role"] == "super_admin"
        and task.get("tool") == "rename_company"
        and not state.get("pending")
    ):
        # Slot filling after an explicit rename request; this only creates a review proposal.
        excluded = {
            "yes",
            "confirm",
            "no",
            "cancel",
            "never mind",
            "not now",
            "not yet",
            "wait",
            "stop",
            "hello",
            "hi",
            "forget it",
        }
        starts_question = re.match(
            r"^(who|what|when|where|why|how|can|could|would|will|should|do|does|did|is|are|am|may|show|list|find|help|tell)\b",
            q,
        )
        if (
            q
            and q not in excluded
            and not starts_question
            and "?" not in text
            and len(text.strip()) <= 160
        ):
            proposed = re.sub(
                r"^(?:the new (?:company )?name is|new name is|call it|change it to|rename it to)\s+",
                "",
                text.strip(),
                flags=re.I,
            ).strip()
            from app.chat.company_plans import execute_plan
            from app.chat.smollm_agent import Decision

            return execute_plan(
                {},
                state,
                Decision(tool="rename_company", arguments={"organization_name": proposed}),
                user,
            )
    return None
