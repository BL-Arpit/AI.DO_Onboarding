"""Scoped saved facts for the planner; no model-provided SQL or mutations."""

import json

from fastapi import HTTPException

from app.engine import domain, records
from app.engine.policy import authorize
from app.services import offer_letters


def read(db, actor, resource, record_id=None):
    if resource == "archived_employees":
        authorize(db, actor, "employees", "restore")
        result = []
        for row in db.execute(
            "SELECT * FROM employees WHERE tenant_id=? AND deleted_at IS NOT NULL ORDER BY name LIMIT 500",
            (actor["tenant_id"],),
        ):
            item = dict(row)
            try:
                authorize(db, actor, "employees", "restore", item)
            except HTTPException as exc:
                if exc.status_code in (403, 404):
                    continue
                raise
            result.append({key: item[key] for key in ("id", "name", "version", "deleted_at")})
        return {"employees": result}
    if resource == "onboarding":
        return records.onboarding(db, actor, record_id)
    if resource == "offers":
        authorize(db, actor, "action:offer.read", "execute")
        result = []
        for row in db.execute(
            "SELECT * FROM offer_letters WHERE tenant_id=? ORDER BY updated_at DESC LIMIT 500",
            (actor["tenant_id"],),
        ):
            if record_id and row["employee_id"] != record_id:
                continue
            try:
                _, person = domain.offer(db, actor, row["id"], "offer.read")
            except HTTPException as exc:
                if exc.status_code in (403, 404):
                    continue
                raise
            if person["user_id"] == actor["id"] and not offer_letters.published(row):
                continue
            result.append(offer_letters.public(db, row))
        return {"offers": result}
    if resource == "requests":
        records.ensure(db)
        grants = authorize(db, actor, "requests", "read")
        sql = "SELECT * FROM employee_requests WHERE tenant_id=?"
        params = [actor["tenant_id"]]
        if all(rule.get("scope") == "self" for rule in grants):
            sql += " AND user_id=?"
            params.append(actor["id"])
        if record_id:
            sql += " AND employee_id=?"
            params.append(record_id)
        result = []
        for row in db.execute(sql + " ORDER BY created DESC LIMIT 500", tuple(params)):
            person = db.execute(
                "SELECT * FROM employees WHERE id=? AND tenant_id=? AND deleted_at IS NULL",
                (row["employee_id"], actor["tenant_id"]),
            ).fetchone()
            if not person:
                continue
            try:
                authorize(db, actor, "requests", "read", dict(person))
            except HTTPException as exc:
                if exc.status_code in (403, 404):
                    continue
                raise
            item = dict(row)
            for key in ("fields", "before_values"):
                item[key] = json.loads(item[key])
            result.append(item)
        return {"requests": result}
    raise HTTPException(422, "Unknown record resource.")
