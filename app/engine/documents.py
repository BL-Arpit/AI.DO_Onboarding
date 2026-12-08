"""Deterministic Markdown authoring grammar. This module does not route chat intents."""

import copy
import hashlib
import unicodedata
from difflib import SequenceMatcher

from fastapi import HTTPException


def normalized(value):
    return " ".join(
        "".join(
            c.casefold() if c.isalnum() else " " for c in unicodedata.normalize("NFKC", value)
        ).split()
    )


def identifier(value):
    words = normalized(value).split()
    key = "_".join("".join(c for c in w if c.isascii()) for w in words).strip("_")
    return key[:55] or "field_" + hashlib.sha256(value.encode()).hexdigest()[:12]


ALIASES = {
    "name": ("name", "full name", "employee name", "naam", "नाम", "पूरा नाम"),
    "email": ("email", "work email", "email address", "ईमेल"),
    "phone": (
        "phone",
        "phone number",
        "mobile",
        "mobile number",
        "contact no",
        "contact number",
        "phon number",
        "फोन",
        "मोबाइल",
    ),
    "joining_date": ("date of joining", "joining date", "doj", "date of joinning"),
    "department": ("department", "dept", "विभाग"),
    "manager_id": ("reports to", "manager", "reporting manager"),
    "address": ("address", "adress", "पता"),
}
DOC_NAMES = {
    "aadhaar": "AADHAAR_CARD",
    "aadhar": "AADHAAR_CARD",
    "आधार": "AADHAAR_CARD",
    "pan": "PAN_CARD",
    "voter id": "VOTER_ID",
    "passport": "PASSPORT",
    "passbook": "BANK_PASSBOOK",
    "cancelled cheque": "CHEQUE",
    "photo": "PHOTO",
}
HEADINGS = {
    "about the company": "company",
    "company": "company",
    "company details": "company",
    "employee details we collect": "fields",
    "employee details": "fields",
    "fields": "fields",
    "documents we ask for": "documents",
    "documents": "documents",
    "steps for a new employee": "steps",
    "steps": "steps",
    "lists i want to see": "views",
    "lists": "views",
    "offer letter": "offer",
}
TYPES = {
    "text": "text",
    "number": "number",
    "date": "date",
    "email": "email",
    "phone": "phone",
    "yes no": "boolean",
    "person": "person",
    "file": "file",
}


def content(line):
    line = line.strip()
    if line[:1] in ("-", "*", "•"):
        return line[1:].strip()
    head, separator, tail = line.partition(".")
    if separator and head.isdigit():
        return tail.strip()
    return line


def bounded(text):
    if not isinstance(text, str) or len(text.encode()) > 100_000:
        raise HTTPException(413, "Keep each settings file below 100 KB.")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def company_markdown(company):
    lines = [
        "# About the company",
        "Company name: " + company["name"],
        "Address: " + company.get("address", ""),
        "",
        "# Employee details we collect",
    ]
    for f in company["fields"]:
        if f.get("archived"):
            continue
        hints = [f["type"]]
        hints += [
            word for word, key in [("required", "required"), ("private", "private")] if f.get(key)
        ]
        if f.get("enum"):
            hints.append("choose from: " + ", ".join(f["enum"]))
        lines.append("- " + f["label"] + " (" + "; ".join(hints) + ")")
    lines += ["", "# Documents we ask for"]
    for d in company["documents"]:
        lines.append(
            "- " + d["label"] + ": Any " + str(d["minimum"]) + " of: " + ", ".join(d["types"])
        )
    lines += ["", "# Steps for a new employee"]
    lines += [
        str(i + 1) + ". " + s["label"] + " (owner: " + s["owner"] + ")"
        for i, s in enumerate(company["steps"])
    ]
    lines += ["", "# Lists I want to see"]
    labels = {f["key"]: f["label"] for f in company["fields"]}
    lines += [
        "- " + v["label"] + ": " + ", ".join(labels.get(k, k) for k in v["columns"])
        for v in company["views"]
    ]
    return "\n".join(lines) + "\n"


def field_line(line, existing, notices, questions, resolutions):
    label, mark, hints = line.partition("(")
    label = label.strip()
    hints = hints.rstrip(") ") if mark else ""
    n = normalized(label)
    key = next((key for key, aliases in ALIASES.items() if n in aliases), identifier(label))
    old = next((f for f in existing if f["key"] == key or normalized(f["label"]) == n), None)
    forced = next((f for f in existing if f["id"] == resolutions.get(label)), None)
    if forced:
        old, key = forced, forced["key"]
    if old is None:
        candidate = max(
            existing,
            key=lambda f: SequenceMatcher(None, n, normalized(f["label"])).ratio(),
            default=None,
        )
        confidence = (
            SequenceMatcher(None, n, normalized(candidate["label"])).ratio() if candidate else 0
        )
        if candidate and confidence >= 0.68:
            resolution = resolutions.get(label)
            if resolution == candidate["id"]:
                old, key = candidate, candidate["key"]
            elif resolution != "new":
                questions.append(
                    {
                        "kind": "rename",
                        "label": label,
                        "candidate_id": candidate["id"],
                        "question": f"Is '{label}' the same as '{candidate['label']}'?",
                        "confidence": round(confidence, 2),
                    }
                )
    if old and old["label"] != label:
        notices.append(f"'{old['label']}' is now labelled '{label}'. Its data stays saved.")
    hint_words = [normalized(v) for v in hints.replace(";", ",").split(",")]
    kind = next((TYPES[w] for w in hint_words if w in TYPES), (old or {}).get("type", "text"))
    if not mark and not old:
        kind = {
            "joining_date": "date",
            "manager_id": "person",
            "email": "email",
            "phone": "phone",
        }.get(key, "text")
    enum = []
    if "choose from:" in hints.casefold():
        position = hints.casefold().index("choose from:") + len("choose from:")
        enum = [v.strip() for v in hints[position:].split(";")[0].split(",") if v.strip()]
        kind = "choice"
    result = dict(
        id=(old or {}).get("id", key),
        key=key,
        label=label,
        type=kind,
        required="required" in hint_words,
        private="private" in hint_words,
        searchable=True,
        archived=False,
        storage=(old or {}).get("storage", "metadata"),
    )
    if enum:
        result["enum"] = list(dict.fromkeys(enum))
    return result


def parse_company(markdown, previous, resolutions=None):
    text = bounded(markdown)
    result = copy.deepcopy(previous)
    notices, questions, errors = [], [], []
    sections = {}
    section = "company"
    unknown = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("<!--") or (line.startswith("(") and line.endswith(")")):
            continue
        if line.startswith("#"):
            title = normalized(line.lstrip("# "))
            section = HEADINGS.get(title, "unknown")
            sections.setdefault(section, [])
            if section == "unknown":
                unknown.append(title)
            continue
        sections.setdefault(section, []).append(content(line))
    if unknown:
        questions += [
            {"kind": "heading", "question": "Which settings section is this?", "label": h}
            for h in unknown
        ]
    for line in sections.get("company", []):
        key, sep, value = line.partition(":")
        if sep and normalized(key) in {"company name", "name"} and value.strip():
            result["name"] = value.strip()
        elif sep and normalized(key) in ALIASES["address"]:
            result["address"] = value.strip()
        elif sep and normalized(key) == "owner":
            questions.append(
                {
                    "kind": "owner",
                    "question": "Owner changes need the separate verified account action.",
                    "label": line,
                }
            )
        elif line and not sep:
            if len(sections.get("company", [])) == 1 and len(line) <= 160:
                result["name"] = line
            else:
                questions.append(
                    {
                        "kind": "company",
                        "label": line,
                        "question": "What company setting does this describe?",
                    }
                )
    if "fields" in sections:
        if len(sections["fields"]) > 500:
            errors.append("Use no more than 500 employee details.")
        fields = []
        for line in sections["fields"][:500]:
            field = field_line(line, previous["fields"], notices, questions, resolutions or {})
            duplicate = next((f for f in fields if f["key"] == field["key"]), None)
            if duplicate:
                duplicate["required"] |= field["required"]
                duplicate["private"] |= field["private"]
                if duplicate["type"] != field["type"]:
                    errors.append("Two items called " + field["label"] + " have different types.")
                notices.append("Two items are both called " + field["label"] + ". I merged them.")
            else:
                fields.append(field)
        for key in ("name", "email"):
            if not any(f["key"] == key and f["required"] for f in fields):
                errors.append("Keep " + key + " as a required identity detail.")
        result["fields"] = fields
    if "documents" in sections:
        documents = []
        for i, line in enumerate(sections["documents"]):
            label, sep, rest = line.partition(":")
            body = rest if sep and normalized(label) != "any 2 of" else line
            words = body.replace(":", " ").split()
            minimum = next((int(w) for w in words if w.isdigit()), 1)
            optional = "optional" in normalized(line).split()
            body = body.replace(" or ", ", ")
            tokens = [part.strip() for part in body.split(",")]
            types = []
            known = {**DOC_NAMES, **{normalized(v): v for v in DOC_NAMES.values()}}
            for token in tokens:
                value = normalized(token.split("(")[0])
                for prefix in ("any " + str(minimum) + " of ", "any " + str(minimum) + " of"):
                    if value.startswith(prefix):
                        value = value[len(prefix) :].strip()
                if value in known:
                    types.append(known[value])
                elif value:
                    types.append(identifier(value).upper())
                    notices.append("This document needs manual HR verification: " + value)
            types = list(dict.fromkeys(types))
            if minimum > len(types) and not optional:
                errors.append(
                    "The number of different documents requested exceeds the available types."
                )
            prior = next(
                (d for d in previous["documents"] if normalized(d["label"]) == normalized(label)),
                None,
            )
            documents.append(
                dict(
                    id=(prior or {}).get("id", identifier(label) if sep else "document_" + str(i)),
                    label=label if sep else line.split("(")[0].strip(),
                    minimum=0 if optional else minimum,
                    types=types,
                )
            )
        result["documents"] = documents
    if "steps" in sections:
        steps = []
        for line in sections["steps"]:
            label, _, hint = line.partition("(")
            label = label.strip()
            owner = hint.rstrip(")").partition(":")[2].strip() if "owner:" in hint else ""
            if not owner:
                owner = next(
                    (role for role in result["roles"] if normalized(role) in normalized(label)), ""
                )
            if not owner:
                questions.append(
                    {
                        "kind": "step_owner",
                        "label": label,
                        "question": "Who is responsible for this step?",
                    }
                )
            old = next(
                (s for s in previous["steps"] if normalized(s["label"]) == normalized(label)), None
            )
            steps.append(
                dict(
                    id=(old or {}).get("id", identifier(label)),
                    label=label,
                    owner=owner,
                    due_days=0,
                )
            )
        if not steps:
            errors.append("Keep at least one onboarding step.")
        result["steps"] = steps
    if "views" in sections:
        views = []
        for line in sections["views"]:
            label, _, columns = line.partition(":")
            resolved = []
            for name in columns.split(","):
                if not name.strip():
                    continue
                f = field_line(
                    name.strip(),
                    result["fields"]
                    + [
                        old
                        for old in previous["fields"]
                        if old["id"] not in {active["id"] for active in result["fields"]}
                    ],
                    notices,
                    questions,
                    resolutions or {},
                )
                resolved_id = (resolutions or {}).get(name.strip())
                if (
                    "fields" in sections
                    and resolved_id
                    and resolved_id != "new"
                    and not any(active["id"] == resolved_id for active in result["fields"])
                ):
                    notices.append("I hid the removed detail from this list: " + f["label"] + ".")
                    continue
                if not any(known["key"] == f["key"] for known in result["fields"]):
                    if "fields" in sections and any(
                        old["key"] == f["key"] for old in previous["fields"]
                    ):
                        notices.append(
                            "I hid the removed detail from this list: " + f["label"] + "."
                        )
                        continue
                    result["fields"].append(f)
                    notices.append("I added the missing list detail " + f["label"] + ".")
                resolved.append(f["key"])
            previous_view = next(
                (v for v in previous["views"] if normalized(v["label"]) == normalized(label)), None
            )
            if previous_view is None:
                matches = [v for v in previous["views"] if v["columns"] == resolved]
                previous_view = matches[0] if len(matches) == 1 else None
            views.append(
                dict(
                    id=(previous_view or {}).get("id", identifier(label)),
                    label=label.strip(),
                    entity="employees",
                    columns=resolved,
                    auto_expand=(previous_view or {}).get("auto_expand", False),
                )
            )
        result["views"] = views
    return result, notices, questions, errors


def rules_markdown(rules, roles):
    lines = [
        "# Roles",
        "- " + ", ".join(roles),
        "",
        "# Permissions",
        "| Role | Resource | Action | Scope | Target roles | PII | Default self | Protected target | Hidden fields |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rules:
        values = [
            r["role"],
            r["resource"],
            r["action"],
            r.get("scope", "tenant"),
            ", ".join(r.get("target_roles", [])),
            "yes" if r.get("pii") else "no",
            "yes" if r.get("default_self") else "no",
            r.get("protected_target_self") or "",
            ", ".join(r.get("hidden_fields", [])),
        ]
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines) + "\n"


def parse_rules(markdown, previous, roles):
    text = bounded(markdown)
    if not text.strip():
        return copy.deepcopy(previous), list(roles), [], []
    result, questions, errors = [], [], []
    header = None
    section = ""
    new_roles = list(roles)
    role_lines = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            section, header = normalized(line.lstrip("# ")), None
            continue
        if section == "roles" and not line.startswith("|"):
            role_lines.extend(identifier(v.strip()) for v in content(line).split(",") if v.strip())
            new_roles = list(dict.fromkeys(role_lines))
            continue
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(not c.strip("-: ") for c in cells):
                continue
            if header is None:
                header = [normalized(c) for c in cells]
                continue
            row = dict(zip(header, cells))
            if {"role", "resource", "action"} <= row.keys():
                result.append(
                    dict(
                        role=identifier(row["role"]),
                        resource=row["resource"],
                        action=row["action"],
                        scope=row.get("scope") or "tenant",
                        target_roles=[
                            identifier(v.strip())
                            for v in row.get("target roles", "").split(",")
                            if v.strip()
                        ],
                        pii=row.get("pii") == "yes",
                        default_self=row.get("default self") == "yes",
                        protected_target_self=row.get("protected target") or None,
                        hidden_fields=[
                            v.strip() for v in row.get("hidden fields", "").split(",") if v.strip()
                        ],
                    )
                )
            else:
                questions.append(
                    {
                        "kind": "permission_table",
                        "label": line,
                        "question": "Review the resource/action permissions understood from this table.",
                    }
                )
        else:
            questions.append(
                {
                    "kind": "rule",
                    "label": content(line),
                    "question": "Review the structured permission for this sentence before publishing.",
                }
            )
    if not result:
        result = copy.deepcopy(previous)
    if "super_admin" not in new_roles:
        errors.append("Keep the protected super admin role reachable.")
    for rule in result:
        if rule["role"] not in new_roles or rule.get("scope", "tenant") not in {
            "self",
            "tenant",
            "team",
        }:
            errors.append("A permission refers to an unknown role or scope.")
    # The platform can never have its protected administrator stripped of its published grants.
    protected = [r for r in previous if r["role"] == "super_admin"]
    for original in protected:
        if not any(
            r["role"] == original["role"]
            and r["resource"] == original["resource"]
            and r["action"] == original["action"]
            and all(
                r.get(key, default) == original.get(key, default)
                for key, default in {
                    "scope": "tenant",
                    "pii": False,
                    "default_self": False,
                    "protected_target_self": None,
                    "target_roles": [],
                    "hidden_fields": [],
                }.items()
            )
            for r in result
        ):
            errors.append("This would remove protected super admin access.")
    return result, new_roles, questions, errors
