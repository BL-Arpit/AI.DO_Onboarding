"""Forgiving company.md parser, stable-identity matcher, and catalog compiler."""

import difflib
import json
import re
import secrets
import time

from fastapi import HTTPException

SYNONYMS = {
    "name": "name",
    "full name": "name",
    "naam": "name",
    "employee name": "name",
    "email": "email",
    "work email": "email",
    "email address": "email",
    "phone": "phone",
    "phon number": "phone",
    "phone number": "phone",
    "mobile": "phone",
    "mobile number": "phone",
    "contact no": "phone",
    "contact number": "phone",
    "doj": "date_of_joining",
    "date of joining": "date_of_joining",
    "date of joinning": "date_of_joining",
    "joining date": "date_of_joining",
    "address": "address",
    "adress": "address",
    "pata": "address",
    "department": "department",
    "dept": "department",
    "reports to": "reports_to",
    "manager": "reports_to",
    "bank account number": "bank_account_number",
    "bank account": "bank_account_number",
}

HINT_TYPES = {
    "number": "number",
    "date": "date",
    "email": "email",
    "phone": "phone",
    "yes/no": "boolean",
    "person": "person",
    "file": "file",
}


def _slug(label):
    norm = " ".join(re.sub(r"[^a-z0-9 ]", " ", label.casefold()).split())
    if norm in SYNONYMS:
        return SYNONYMS[norm]
    return re.sub(r"[^a-z0-9]+", "_", norm).strip("_") or "field"


def _infer_type(label):
    low = label.casefold()
    if "email" in low:
        return "email"
    if "phone" in low or "mobile" in low or "contact" in low:
        return "phone"
    if "date" in low or "doj" in low or "dob" in low:
        return "date"
    if "salary" in low or "age" in low or "days" in low or "count" in low:
        return "number"
    return "text"


def _parse_field_line(raw):
    text = re.sub(r"^(?:[-*]|\d+\.)\s*", "", raw.strip())
    if not text or (text.startswith("(") and text.endswith(")")):
        return None
    hints = []
    m = re.search(r"\(([^)]+)\)\s*$", text)
    if m:
        hints = [h.strip() for h in m.group(1).split(",") if h.strip()]
        label = text[: m.start()].strip()
    else:
        label = text
    if not label:
        return None
    required = any(h.casefold() == "required" for h in hints)
    pii = any(h.casefold() == "private" for h in hints)
    enum_vals = []
    ftype = None
    for h in hints:
        hl = h.casefold()
        if hl.startswith("choose from:"):
            ftype = "enum"
            enum_vals = [v.strip() for v in h.split(":", 1)[1].split(",") if v.strip()]
        elif hl in HINT_TYPES:
            ftype = HINT_TYPES[hl]
    if ftype is None:
        ftype = _infer_type(label)
    key = _slug(label)
    if key in ("name", "email"):
        required = True
    return {
        "key": key,
        "label": label,
        "field_type": ftype,
        "required": required,
        "pii": pii or key == "bank_account_number",
        "enum": enum_vals,
    }


def _infer_step_owner(text):
    low = text.casefold()
    if "employee" in low:
        return "employee"
    if "owner" in low:
        return "owner"
    if "manager" in low:
        return "manager"
    if "hr" in low:
        return "hr_admin"
    return "hr_admin"


def parse_company_md(markdown):
    """Forgiving deterministic parser for company.md."""
    if not isinstance(markdown, str):
        raise HTTPException(422, "Markdown must be text.")
    if len(markdown.encode("utf-8", errors="replace")) > 100 * 1024:
        raise HTTPException(413, "company.md exceeds 100 KB.")
    markdown = markdown.replace("\r\n", "\n").replace("\r", "\n")

    company = {"name": "My Company", "address": "", "owner": None}
    fields = []
    seen_keys = {}
    documents = []
    steps = []
    lists = []
    offer = {"signed_by": []}
    notices = []
    uncertain = []

    section = None
    for raw_line in markdown.split("\n"):
        line = raw_line.strip()
        if not line or line.startswith("<!--"):
            continue
        if line.startswith("#"):
            sec = line.lstrip("#").strip().casefold()
            if "about" in sec or "company" in sec:
                section = "company"
            elif "detail" in sec or "field" in sec:
                section = "fields"
            elif "document" in sec:
                section = "documents"
            elif "step" in sec:
                section = "steps"
            elif "list" in sec or "sheet" in sec:
                section = "lists"
            elif "offer" in sec:
                section = "offer"
            else:
                section = None
            continue

        if section == "company":
            if ":" in line:
                k, v = line.split(":", 1)
                kl = k.strip().casefold()
                val = v.strip()
                if "name" in kl and val:
                    company["name"] = val
                elif ("address" in kl or "adress" in kl or "pata" in kl) and val:
                    company["address"] = val
                elif "owner" in kl and val:
                    parts = [p.strip() for p in val.split(",") if p.strip()]
                    company["owner"] = {
                        "name": parts[0] if parts else "Owner",
                        "email": next((p for p in parts if "@" in p), ""),
                        "phone": next((p for p in parts[1:] if "@" not in p), ""),
                    }
        elif section == "fields":
            parsed = _parse_field_line(line)
            if not parsed:
                continue
            if parsed["key"] in seen_keys:
                notices.append(f"Two items are both called {parsed['label']}. I merged them.")
                continue
            seen_keys[parsed["key"]] = parsed
            fields.append(parsed)
        elif section == "documents":
            text = re.sub(r"^(?:[-*]|\d+\.)\s*", "", line)
            optional = "(optional)" in text.casefold()
            clean_text = re.sub(r"\(optional\)", "", text, flags=re.I).strip()
            m_any = re.match(r"any\s+(\d+)\s+of:\s*(.+)", clean_text, re.I)
            if m_any:
                count = int(m_any.group(1))
                types = [t.strip() for t in m_any.group(2).split(",") if t.strip()]
                documents.append({"key": "doc_group_" + str(len(documents) + 1), "label": clean_text, "category": "government", "rule_type": "any_n_of", "required_count": count, "accepted_types": types, "optional": optional})
            elif ":" in clean_text:
                lbl, rest = clean_text.split(":", 1)
                types = [t.strip() for t in re.split(r",|\bor\b", rest, flags=re.I) if t.strip()]
                documents.append({"key": _slug(lbl), "label": lbl.strip(), "category": "bank" if "bank" in lbl.casefold() else "general", "rule_type": "any_n_of", "required_count": 0 if optional else 1, "accepted_types": types, "optional": optional})
            else:
                documents.append({"key": _slug(clean_text), "label": clean_text, "category": "general", "rule_type": "single", "required_count": 0 if optional else 1, "accepted_types": [clean_text], "optional": optional})
        elif section == "steps":
            text = re.sub(r"^(?:[-*]|\d+\.)\s*", "", line)
            if text:
                steps.append({"key": _slug(text)[:40], "label": text, "owner": _infer_step_owner(text)})
        elif section == "lists":
            text = re.sub(r"^(?:[-*]|\d+\.)\s*", "", line)
            if ":" in text:
                title, cols = text.split(":", 1)
                col_list = [c.strip() for c in cols.split(",") if c.strip()]
                lists.append({"key": _slug(title), "title": title.strip(), "columns": col_list})
        elif section == "offer":
            if ":" in line:
                k, v = line.split(":", 1)
                if "sign" in k.casefold():
                    offer["signed_by"] = [s.strip() for s in v.split(",") if s.strip()]

    # Safe defaults if sections were blank
    if not any(f["key"] == "name" for f in fields):
        fields.insert(0, {"key": "name", "label": "Full name", "field_type": "text", "required": True, "pii": False, "enum": []})
        notices.append("Added required Full name field.")
    if not any(f["key"] == "email" for f in fields):
        fields.insert(1, {"key": "email", "label": "Work email", "field_type": "email", "required": True, "pii": False, "enum": []})
        notices.append("Added required Work email field.")

    # Auto-add missing fields referenced in lists
    field_keys = {f["key"] for f in fields}
    for lst in lists:
        for col in lst["columns"]:
            ck = _slug(col)
            if ck not in field_keys and ck not in {"status", "step", "days_waiting"}:
                fields.append({"key": ck, "label": col, "field_type": _infer_type(col), "required": False, "pii": False, "enum": []})
                field_keys.add(ck)
                notices.append(f"Added '{col}' to employee details because it is used in '{lst['title']}'.")

    understood = [
        f"Company: {company['name']}",
        f"{len(fields)} employee detail fields",
        f"{len(documents)} document requirements",
        f"{len(steps)} onboarding steps",
        f"{len(lists)} lists",
    ]
    return {
        "company": company,
        "fields": fields,
        "documents": documents,
        "steps": steps,
        "lists": lists,
        "offer": offer,
        "notices": notices,
        "uncertain": uncertain,
        "understood": understood,
    }


def compile_company_md(db, tenant_id, markdown, actor_id, version=None):
    """Compile company.md into catalog tables in a single transaction; remove = archive."""
    parsed = parse_company_md(markdown)
    now = time.time()
    existing_fields = {
        r["key"]: dict(r)
        for r in db.execute("SELECT * FROM meta_fields WHERE tenant_id=? AND entity_key='employee'", (tenant_id,)).fetchall()
    }
    incoming_keys = {f["key"] for f in parsed["fields"]}
    added = []
    removed = []
    renamed = []

    for idx, f in enumerate(parsed["fields"]):
        k = f["key"]
        if k in existing_fields:
            db.execute(
                """UPDATE meta_fields SET label=?, field_type=?, required=?, pii=?, enum_json=?, archived=0, sort_order=?
                   WHERE tenant_id=? AND entity_key='employee' AND key=?""",
                (f["label"], f["field_type"], 1 if f["required"] else 0, 1 if f["pii"] else 0, json.dumps(f["enum"]), idx, tenant_id, k),
            )
        else:
            # Check fuzzy rename against archived/missing fields
            best = difflib.get_close_matches(k, [ek for ek in existing_fields if ek not in incoming_keys], n=1, cutoff=0.8)
            if best:
                old_k = best[0]
                renamed.append({"from": old_k, "to": k})
                db.execute(
                    "UPDATE meta_fields SET key=?, label=?, archived=0, sort_order=? WHERE tenant_id=? AND entity_key='employee' AND key=?",
                    (k, f["label"], idx, tenant_id, old_k),
                )
            else:
                added.append(k)
                db.execute(
                    """INSERT INTO meta_fields(id,tenant_id,entity_key,key,label,field_type,required,pii,enum_json,validation_json,searchable,archived,storage,sort_order,created_at)
                       VALUES(?,?,?,?,?,?,?,?,?,'{}',0,0,'json',?,?)""",
                    (secrets.token_hex(12), tenant_id, "employee", k, f["label"], f["field_type"], 1 if f["required"] else 0, 1 if f["pii"] else 0, json.dumps(f["enum"]), idx, now),
                )

    for ek, row in existing_fields.items():
        if ek not in incoming_keys and not row["archived"] and not any(r["from"] == ek for r in renamed):
            if ek in ("name", "email"):
                raise HTTPException(422, f"Cannot remove required identity field '{ek}'.")
            removed.append(ek)
            db.execute(
                "UPDATE meta_fields SET archived=1 WHERE tenant_id=? AND entity_key='employee' AND key=?",
                (tenant_id, ek),
            )

    # Documents: archive old, upsert new
    db.execute("UPDATE document_requirements SET archived=1 WHERE tenant_id=?", (tenant_id,))
    for d in parsed["documents"]:
        db.execute(
            """INSERT INTO document_requirements(id,tenant_id,key,label,category,rule_type,required_count,accepted_types_json,optional,archived)
               VALUES(?,?,?,?,?,?,?,?,?,0)
               ON CONFLICT(tenant_id,key) DO UPDATE SET label=excluded.label, required_count=excluded.required_count, accepted_types_json=excluded.accepted_types_json, optional=excluded.optional, archived=0""",
            (secrets.token_hex(12), tenant_id, d["key"], d["label"], d["category"], d["rule_type"], d["required_count"], json.dumps(d["accepted_types"]), 1 if d["optional"] else 0),
        )

    # Views
    for lst in parsed["lists"]:
        db.execute(
            """INSERT INTO meta_views(id,tenant_id,key,title,entity_key,columns_json,filters_json,sort_json,archived)
               VALUES(?,?,?,?,'employee',?,'{}','[]',0)
               ON CONFLICT(tenant_id,key) DO UPDATE SET title=excluded.title, columns_json=excluded.columns_json, archived=0""",
            (secrets.token_hex(12), tenant_id, lst["key"], lst["title"], json.dumps(lst["columns"])),
        )

    if version is None:
        row = db.execute("SELECT COALESCE(MAX(version), 0) AS v FROM config_versions WHERE tenant_id=?", (tenant_id,)).fetchone()
        version = (row["v"] if row else 0) + 1
    diff = {"added": added, "removed": removed, "renamed": renamed}
    db.execute(
        "INSERT INTO config_versions(tenant_id,version,company_md,rules_md,diff_json,actor,created_at) VALUES(?,?,?,?,?,?,?)",
        (tenant_id, version, markdown, "", json.dumps(diff), actor_id, now),
    )
    return {**parsed, "diff": diff, "version": version}
