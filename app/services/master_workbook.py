"""One current workbook, built from scoped saved facts across chats and imports."""

from app.engine import records
from app.engine.policy import authorize
from app.engine.query import query
from app.engine.storage import audit
from app.services.excel import export_excel


def build(db, actor):
    authorize(db, actor, "action:sheets.download", "execute")
    selected = query(db, actor, {"entity": "employees", "select": ["id"], "limit": 50000})
    people = []
    core = {"name", "email", "phone", "client", "track"}
    for item in selected["rows"]:
        facts = records.onboarding(db, actor, item["id"])
        values = facts["values"]
        people.append(
            {
                "id": facts["id"],
                "status": facts["status"],
                **{key: values.get(key, "") for key in core},
                "metadata": {key: value for key, value in values.items() if key not in core},
                "fields": facts.get("fields", {}),
                "verification": facts.get("verification", {}),
            }
        )
    audit(db, actor, "master.export", "employees", {"count": len(people)})
    return export_excel(people)
