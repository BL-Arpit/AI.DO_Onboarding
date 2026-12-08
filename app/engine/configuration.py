"""Publish the two authoring documents as one validated, versioned catalog transaction."""

import json
import math
import time
from datetime import date

from fastapi import HTTPException

from app.engine import catalog, documents
from app.engine.policy import authorize
from app.engine.storage import audit, encode


def typed(value, field):
    if value is None or value == "":
        return None
    if not isinstance(value, (str, int, float, bool)):
        raise ValueError("Use a single typed field value")
    kind = field["type"]
    if kind == "number":
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("Use a finite number")
        return number
    if kind == "boolean":
        if type(value) is bool:
            return value
        text = str(value).casefold()
        if text not in {"yes", "no", "true", "false", "1", "0"}:
            raise ValueError("Choose yes or no")
        return text in {"yes", "true", "1"}
    if kind == "date":
        return date.fromisoformat(str(value)).isoformat()
    if kind == "choice" and value not in field.get("enum", []):
        raise ValueError("Choose one of the listed values")
    if kind == "email":
        from app.schemas.employee import EmployeeInput

        return EmployeeInput.email_clean(str(value))
    if kind == "phone":
        from app.schemas.employee import EmployeeInput

        return EmployeeInput.phone_clean(str(value))
    if len(str(value)) > 10000:
        raise ValueError("Keep a field value below 10,000 characters")
    return str(value)


def preview(db, actor, company_md, rules_md, resolutions=None, step_mapping=None):
    previous = catalog.current(db, actor["tenant_id"])
    authorize(db, actor, "configuration", "publish")
    company, notices, questions, errors = documents.parse_company(
        company_md, previous["company"], resolutions
    )
    policies, roles, rule_questions, rule_errors = documents.parse_rules(
        rules_md, previous["rules"], previous["company"]["roles"]
    )
    company["roles"] = roles
    questions += rule_questions
    errors += rule_errors
    from app.engine.policy import GUARDRAILS

    forbidden = set(GUARDRAILS["protected_fields"]) & {f["key"] for f in company["fields"]}
    if forbidden:
        errors.append(
            "These names are reserved for protected system information: "
            + ", ".join(sorted(forbidden))
        )
    for role in set(previous["company"]["roles"]) - set(roles):
        count = db.execute(
            "SELECT count(*) AS n FROM users WHERE tenant_id=? AND role=?",
            (actor["tenant_id"], role),
        ).fetchone()["n"]
        if count:
            errors.append(
                "Move the existing accounts to an approved role before hiding their current role."
            )
    old = {f["id"]: f for f in previous["company"]["fields"] if not f.get("archived")}
    new = {f["id"]: f for f in company["fields"] if not f.get("archived")}
    removed = [old[i] for i in old.keys() - new.keys()]
    added = [new[i] for i in new.keys() - old.keys()]
    renamed = [
        {"id": i, "before": old[i]["label"], "after": new[i]["label"]}
        for i in old.keys() & new.keys()
        if old[i]["label"] != new[i]["label"]
    ]
    conversions, missing = [], []
    population = [
        dict(r)
        for r in db.execute(
            "SELECT * FROM employees WHERE tenant_id=? AND deleted_at IS NULL",
            (actor["tenant_id"],),
        )
    ]
    for field in company["fields"]:
        if field.get("archived"):
            continue
        absent = 0
        changed = old.get(field["id"], {}).get("type") not in (None, field["type"])
        failures = 0
        for person in population:
            values = {
                **json.loads(person.get("metadata", "{}")),
                **{k: v for k, v in person.items() if k != "metadata"},
            }
            value = values.get(field["key"])
            if value in (None, ""):
                absent += 1
            if changed:
                try:
                    typed(value, field)
                except (ValueError, TypeError):
                    failures += 1
        if changed:
            conversions.append({"field": field["key"], "failure_count": failures})
            if failures:
                errors.append(
                    "Some existing values cannot become "
                    + field["type"]
                    + ". Hide the old detail and create a new one instead."
                )
        if field["required"] and absent:
            missing.append({"field": field["key"], "count": absent})
    # A missing field in a retained list is archived from that list, not re-added.
    active = {f["key"] for f in new.values()}
    for view in company["views"]:
        view["columns"] = [c for c in view["columns"] if c in active]
        if view.get("auto_expand"):
            for field in added:
                if field["key"] not in view["columns"]:
                    view["columns"].append(field["key"])
                    notices.append(
                        "I added "
                        + field["label"]
                        + " to "
                        + view["label"]
                        + ". Visibility still follows permissions."
                    )
    old_steps = {s["id"] for s in previous["company"]["steps"]}
    new_steps = {s["id"] for s in company["steps"]}
    migrations = []
    for state in old_steps - new_steps:
        count = db.execute(
            "SELECT count(*) AS n FROM workflow_instances WHERE tenant_id=? AND state=?",
            (actor["tenant_id"], state),
        ).fetchone()["n"]
        if count:
            target = (step_mapping or {}).get(state)
            if target not in new_steps:
                questions.append(
                    {
                        "kind": "step_mapping",
                        "label": state,
                        "count": count,
                        "question": "Where should employees currently on this step go?",
                    }
                )
            else:
                migrations.append({"from": state, "to": target, "count": count})
    company["fields"] += [{**f, "archived": True} for f in removed]
    # Keep earlier archived identities too, enabling stable delete/re-add and rollback.
    ids = {f["id"] for f in company["fields"]}
    company["fields"] += [
        f for f in previous["company"]["fields"] if f["id"] not in ids and f.get("archived")
    ]
    compiled = {"company": company, "rules": policies, "notices": notices, "questions": questions}
    result = {
        "expected_version": previous["version"],
        "compiled": compiled,
        "errors": list(dict.fromkeys(errors)),
        "impact": {
            "added": added,
            "removed": [
                {
                    "id": f["id"],
                    "label": f["label"],
                    "affected_count": sum(
                        (
                            json.loads(p.get("metadata", "{}")).get(f["key"], p.get(f["key"]))
                            not in (None, "")
                        )
                        for p in population
                    ),
                }
                for f in removed
            ],
            "renamed": renamed,
            "type_changes": conversions,
            "to_complete": missing,
            "step_mapping": migrations,
            "preserved": [
                "Employee values",
                "Uploaded files",
                "Existing accounts and sign-in methods",
            ],
        },
        "company_md": company_md,
        "rules_md": rules_md,
    }
    return result


def publish(db, actor, payload):
    authorize(db, actor, "configuration", "publish")
    # Do not trust a model or browser to supply an already-compiled policy.
    checked = preview(
        db,
        actor,
        payload["company_md"],
        payload["rules_md"],
        payload.get("resolutions"),
        payload.get("step_mapping"),
    )
    if checked["expected_version"] != payload["expected_version"]:
        raise HTTPException(409, "Configuration changed. Review it again.")
    if checked["errors"] or checked["compiled"]["questions"]:
        raise HTTPException(
            422, {"errors": checked["errors"], "questions": checked["compiled"]["questions"]}
        )
    for migration in checked["impact"]["step_mapping"]:
        db.execute(
            "UPDATE workflow_instances SET state=?,version=version+1 WHERE tenant_id=? AND state=?",
            (migration["to"], actor["tenant_id"], migration["from"]),
        )
    changed_types = {
        f["key"]: f
        for f in checked["compiled"]["company"]["fields"]
        if f["key"] in {c["field"] for c in checked["impact"]["type_changes"]}
    }
    if changed_types:
        for person in db.execute(
            "SELECT id,metadata FROM employees WHERE tenant_id=?", (actor["tenant_id"],)
        ).fetchall():
            values = json.loads(person["metadata"])
            for key, field in changed_types.items():
                if key in values:
                    values[key] = typed(values[key], field)
            db.execute(
                "UPDATE employees SET metadata=? WHERE tenant_id=? AND id=?",
                (encode(values), actor["tenant_id"], person["id"]),
            )
    result = catalog.persist(
        db,
        actor["tenant_id"],
        documents.company_markdown(checked["compiled"]["company"]),
        payload["rules_md"],
        checked["compiled"],
        actor["id"],
        payload["expected_version"],
    )
    audit(
        db,
        actor,
        "configuration.publish",
        "catalog",
        {"version": result, "impact": checked["impact"]},
    )
    return {"version": result, "impact": checked["impact"], "undo_until": time.time() + 7 * 86400}


def rollback_payload(db, actor, target):
    authorize(db, actor, "configuration", "publish")
    latest = catalog.current(db, actor["tenant_id"])
    if (
        db.execute(
            "SELECT created FROM config_versions WHERE tenant_id=? AND version=?",
            (actor["tenant_id"], latest["version"]),
        ).fetchone()["created"]
        + 7 * 86400
        < time.time()
    ):
        raise HTTPException(409, "The seven-day undo period has ended.")
    row = db.execute(
        "SELECT * FROM config_versions WHERE tenant_id=? AND version=?",
        (actor["tenant_id"], target),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Configuration version unavailable.")
    return {
        "company_md": row["company_md"],
        "rules_md": row["rules_md"],
        "expected_version": latest["version"],
    }
