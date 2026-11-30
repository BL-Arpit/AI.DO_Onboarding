"""Validated company operations for the shared model planner; no phrase matching."""

import secrets
from app.api import organizations
from app.chat import customer_setup
from app.services.tenant_metadata import configuration, TenantSchema


def execute_plan(thread, state, decision, user):
    from app.chat.onboarding_agent import Turn

    tool, args = decision.tool, decision.arguments
    if tool == "company_overview":
        config = configuration(user.get("tenant_id"))
        return (
            f"Here are {config['name']}’s current onboarding settings. Only your super admin can change them.",
            {
                "type": "company_configuration",
                "configuration": config,
            },
        )
    if tool == "help":
        from app.chat.workflow_guide import profile_result

        if user["role"] == "employee":
            from app.api.onboarding import profile

            return profile_result(profile(user=user))
        config = configuration(user.get("tenant_id"))
        return (
            "Your role is "
            + user["role"]
            + ". The company configuration below defines the onboarding fields and document rules. Owners appoint HR; HR adds employees and reviews submitted applications; employees upload and submit their own documents.",
            {"type": "company_configuration", "configuration": config},
        )
    organizations.super_admin(user)
    if tool == "register_company":
        from app.chat.onboarding_agent import _proposal

        if user["tenant_id"] != "default":
            return "Your company is already registered. Only its name can be changed.", None
        if not args.organization_name:
            return "What is your company name?", None
        return _proposal(
            state,
            "register_company",
            {"name": args.organization_name},
            f"Register {args.organization_name} as your company?",
        )
    if tool == "rename_company":
        from app.api import administration as admin
        from app.chat.onboarding_agent import _proposal
        from app.repositories.database import connection
        from fastapi import HTTPException

        if user["tenant_id"] == "default":
            raise HTTPException(
                409,
                "Finish the owner invitation first. The company name can be corrected in that draft.",
            )
        config = configuration(user["tenant_id"])
        if not args.organization_name or not args.organization_name.strip():
            state["task_draft"] = {
                "tool": "rename_company",
                "values": {},
                "missing": ["organization_name"],
            }
            return "What should the new company name be? Nothing has changed yet.", None
        values = {"name": args.organization_name.strip(), "expected_version": config["version"]}
        if args.name:
            with connection() as db:
                owners = db.execute(
                    "SELECT * FROM users WHERE tenant_id=? AND role='owner'", (user["tenant_id"],)
                ).fetchall()
            if len(owners) != 1:
                raise HTTPException(
                    409,
                    "Your company must have exactly one owner before correcting the owner name.",
                )
            values.update(owner_name=args.name, owner_revision=admin.revision(owners[0]))
        # An unrelated unfinished invitation must not capture later confirmations.
        for key in ("task_draft", "setup", "schema_chat"):
            state.pop(key, None)
        summary = f"Rename {config['name']} to {values['name']}? The company and its accounts stay the same."
        if args.name:
            summary += f" Also correct the owner's name to {args.name}."
        return _proposal(state, "company_rename", values, summary)
    if tool == "invite_owner":
        from app.repositories.database import connection

        with connection() as db:
            has_owner = bool(
                db.execute(
                    "SELECT 1 FROM users WHERE tenant_id=? AND role='owner'", (user["tenant_id"],)
                ).fetchone()
            )
        if user["tenant_id"] != "default" and has_owner:
            state.pop("task_draft", None)
            return (
                "Your company already has its owner. You can rename the company or correct that owner's details; another company or owner cannot be added.",
                None,
            )
        task = state.get("task_draft", {})
        values = (
            dict(task.get("values", {}))
            if task.get("tool") == tool and not decision.new_task
            else {}
        )
        values.update(
            args.model_dump(exclude_none=True, include={"name", "email", "organization_name"})
        )
        state["task_draft"] = {"tool": tool, "values": values}
        state.pop("pending", None)
        if user["tenant_id"] != "default":
            values["organization_name"] = configuration(user["tenant_id"])["name"]
        else:
            return "First register your company. What is its name?", None
        missing = [k for k in ("name", "email") if not values.get(k)]
        if missing:
            labels = {
                "organization_name": "company name",
                "name": "owner’s full name",
                "email": "owner’s work email",
            }
            return "I have kept the owner setup details. Please provide " + ", ".join(
                labels[k] for k in missing
            ) + ". Nothing has been created yet.", {
                "type": "task_progress",
                "goal": "Invite company owner",
                "known": values,
                "missing": missing,
            }
        from app.chat.onboarding_agent import _proposal

        return _proposal(
            state,
            "assign_owner",
            {"owner": {"name": values["name"], "email": values["email"]}},
            f"Invite {values['name']} at {values['email']} as your company's one owner?",
        )
    config = configuration(user.get("tenant_id"))
    org = {"id": user["tenant_id"], "name": config["name"], "version": config["version"]}
    task = state.get("task_draft", {})
    draft = (
        dict(task.get("schema", {})) if task.get("tool") == tool and not decision.new_task else {}
    )
    if draft and task.get("version") != config["version"]:
        from fastapi import HTTPException

        raise HTTPException(
            409,
            "The company configuration changed while this draft was open. Start a new configuration draft and review the current rules.",
        )
    schema = {k: config[k] for k in TenantSchema.model_fields}
    if draft:
        schema.update(draft)
    changes = args.model_dump(exclude_none=True)
    fields = {f["key"]: dict(f) for f in schema["fields"]}
    for key in changes.pop("remove_fields", []) or []:
        fields.pop(key, None)
    for field in changes.pop("schema_fields", []) or []:
        fields[field.get("key", "")] = field
    schema["fields"] = list(fields.values())
    schema.update({k: v for k, v in changes.items() if k in TenantSchema.model_fields})
    schema = TenantSchema.model_validate(schema).model_dump()
    state["task_draft"] = {"tool": tool, "schema": schema, "version": config["version"]}
    customer_setup.draft(state, schema, org)
    return customer_setup.respond(
        thread,
        state,
        Turn(
            text="Review company configuration",
            draft_id=state["setup"]["id"],
            setup={"expected_version": org["version"], "schema_definition": schema},
        ),
        user,
    )
