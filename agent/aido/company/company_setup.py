"""Translate the editable company message into tenant settings without executing SQL from text."""

from copy import deepcopy
import re
from sqlalchemy import select
from aido.storage.database import ROOT, defaults, require, rules

TEMPLATE = (ROOT / "config/first-run.md").read_text(encoding="utf8")
FIELDS = {
    "Company name": "name",
    "Address": "address",
    "Signatory": "signatory",
    "Locations": "locations",
    "Departments": "departments",
    "Job titles": "titles",
    "Reporting order": "reporting_order",
}
ROLES = {"Owner": "owner", "HR admin": "hr_admin", "HR verifier": "hr_approver"}
LABELS = {s.split(":")[0] for s in TEMPLATE.splitlines() if ":" in s}
BASE = {"name", "email", "phone"}
GENERIC = {
    "offer": defaults["templates"]["offer"],
    "approval": "{{company.name}}\n{{company.address}}\n\nAPPROVAL LETTER\n\nDear {{record.employee_name}},\nYour request for {{request.subject}} was approved on {{request.date}}.\n\n{{company.signatory}}",
}


def contents(db, c, a):
    """Rebuild the editor from live settings and active accounts, never from chat."""
    cfg, version = db.company_config(c, a["tenant"])
    u = db.users
    people = c.execute(
        select(u.c.name, u.c.email, u.c.role)
        .where(
            u.c[db.tenant] == a["tenant"],
            u.c.role.in_(ROLES.values()),
            u.c.disabled == 0,
        )
        .order_by(u.c.email)
    ).all()
    values = {label: cfg["company"].get(key) for label, key in FIELDS.items()}
    values["Owners also manage HR"] = "Yes" if cfg["access"].get("owner_hr") else "No"
    values["Stakeholders and promoters"] = cfg["access"].get("stakeholders", "None")
    for label, role in ROLES.items():
        values[label] = [f"{r.name} | {r.email}" for r in people if r.role == role] or ["None"]
    for required, label in [(True, "Required"), (False, "Optional")]:
        values[label + " extra columns"] = (
            ", ".join(
                f["key"]
                for f in cfg["fields"]
                if f["key"] not in BASE
                and not f.get("archived")
                and bool(f.get("required")) == required
            )
            or "None"
        )
    for doc in cfg["documents"]:
        key = doc["id"]
        if key in ("government", "bank"):
            values[key.title() + " document types"] = ", ".join(doc["types"])
            values[f"Minimum {key} documents"] = str(doc["minimum"])
    for step in cfg["workflows"]["onboarding"]["steps"]:
        if step["id"] in ("documents", "review"):
            values[
                "Days to submit documents"
                if step["id"] == "documents"
                else "Days for HR review"
            ] = str(step["due_days"])
    values["Require a different person to approve"] = (
        "Yes" if cfg["access"].get("require_different_maker") else "No"
    )
    for kind, generic in GENERIC.items():
        text = cfg["templates"].get(kind)
        if text and text != generic:
            values[f"Use a custom {kind} letter"] = "Yes"
            values[kind.title() + " letter text"] = text.replace("\n", "\\n")
    values["Future services"] = ", ".join(cfg.get("future_services", [])) or "None"
    values["Table"] = [
        k + " | " + ", ".join(f"{n} {t}" for n, t in fields.items())
        for k, fields in cfg.get("service_tables", {}).items()
    ]
    lines = []
    for line in TEMPLATE.splitlines():
        label = line.partition(":")[0]
        val = values.get(label)
        if val:
            lines.extend(
                f"{label}: {item}" for item in (val if isinstance(val, list) else [val])
            )
        else:
            lines.append(line)
    return dict(template="\n".join(lines), revision=version)


def configure(original, data):
    """Validate the edited form and return a new configuration while preserving existing schema."""
    from aido.company.company_tables import definitions

    cfg = deepcopy(original)
    tables = definitions(data["Table"])
    for key, fields in original.get("service_tables", {}).items():
        require(
            key in tables and fields.items() <= tables[key].items(),
            "Keep existing tables, columns and types. Check " + key,
            422,
        )
    cfg["service_tables"] = tables

    def items(label):
        """Split a comma-separated list, rejecting repeated or empty entries."""
        values = [s.strip() for s in data[label].split(",")]
        require(
            all(values) and len(set(values)) == len(values),
            f"Check {label} for blank or repeated items.",
            422,
        )
        return [] if data[label].lower() == "none" else values

    def number(label, limit):
        """Validate a positive decimal form value against its field-specific maximum."""
        value = data[label]
        require(
            bool(re.fullmatch("[0-9]{1,3}", value)) and 1 <= int(value) <= limit,
            f"{label} must be between 1 and {limit}.",
            422,
        )
        return int(value)

    def yes(label):
        """Require an explicit yes or no before changing a policy or template."""
        require(
            data[label].lower() in ("yes", "no"), f"Answer Yes or No for {label}.", 422
        )
        return data[label].lower() == "yes"

    cfg["company"].update({key: data[label] for label, key in FIELDS.items()})
    for label in ("Departments", "Locations", "Job titles"):
        items(label)
    cfg["access"].update(owner_hr=yes("Owners also manage HR"),
                         stakeholders=data["Stakeholders and promoters"])
    fields = {f["key"]: f for f in cfg["fields"]}
    extra = set()
    blocked = (
        BASE
        | set(rules["protected_fields"])
        | {
            "tenant_id",
            "user_id",
            "created_by",
            "deleted_at",
            "fields",
            "google_sub",
            "account_version",
            "disabled",
            "must_change",
            "__proto__",
            "constructor",
            "prototype",
        }
    )
    for label in ("Required", "Optional"):
        for title in items(label + " extra columns"):
            key = re.sub(r" +", "_", title.lower())
            if label == "Optional" and key in extra and fields[key].get("required"):
                continue
            require(
                re.fullmatch("[a-z][a-z0-9_]{0,28}", key)
                and key not in extra | blocked
                and not fields.get(key, {}).get("archived"),
                f"Invalid, duplicate or protected column: {title}",
                422,
            )
            extra.add(key)
            fields.setdefault(
                key,
                dict(
                    key=key,
                    label=title.replace("_", " ").title(),
                    type="string",
                    archived=False,
                ),
            )["required"] = label == "Required"
    missing = {k for k, f in fields.items() if not f.get("archived")} - BASE - extra
    require(
        not missing, "Keep existing columns listed: " + ", ".join(sorted(missing)), 422
    )
    require(len(fields) <= 256, "Maximum 256 employee fields.", 422)
    cfg["fields"] = list(fields.values())
    for view in cfg["views"]:
        if view["id"] == "employees":
            view["columns"] = list(
                dict.fromkeys(view["columns"] + [k for k in fields if k in extra])
            )
    used = set()
    for group in ("government", "bank"):
        doc = next((d for d in cfg["documents"] if d["id"] == group), None)
        require(doc is not None, "Missing document group: " + group, 422)
        codes = [
            v.upper().replace(" ", "_")
            for v in items(group.title() + " document types")
        ]
        require(
            codes
            and len(set(codes)) == len(codes)
            and not used.intersection(codes)
            and all(re.fullmatch("[A-Z][A-Z0-9_]{0,63}", v) for v in codes),
            "Use different document codes for each group.",
            422,
        )
        used.update(codes)
        doc.update(
            types=codes, minimum=number(f"Minimum {group} documents", len(codes))
        )
    steps = {s["id"]: s for s in cfg["workflows"]["onboarding"]["steps"]}
    for key, label in (
        ("documents", "Days to submit documents"),
        ("review", "Days for HR review"),
    ):
        require(key in steps, "Missing workflow step: " + key, 422)
        steps[key]["due_days"] = number(label, 365)
    cfg["access"]["require_different_maker"] = yes(
        "Require a different person to approve"
    )
    for kind, generic in GENERIC.items():
        custom = yes(f"Use a custom {kind} letter")
        text = data[kind.title() + " letter text"]
        require(
            custom != (text.lower() == "generic"),
            f"Use Generic with No or provide {kind} wording with Yes.",
            422,
        )
        cfg["templates"][kind] = text.replace("\\n", "\n") if custom else generic
    cfg["future_services"] = items("Future services")
    return cfg
