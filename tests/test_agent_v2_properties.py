"""Deterministic adversarial edits and SQL boundary properties, with real storage."""

# ruff: noqa: F811
import json
import random

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.engine import catalog, configuration, documents, views
from app.engine.query import compile_query, query
from app.repositories.database import connection
from tests.test_agent_v2_engine import engine  # noqa: F401
from tests.test_company_roleplays import isolate_external_services, world  # noqa: F401


@given(st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=150))
@settings(
    max_examples=50, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
def test_filter_input_never_changes_sql_or_tenant_scope(engine, value):
    _, (_, _, hr, _), _, _ = engine
    with connection() as db:
        clean = {
            "entity": "employees",
            "select": ["name"],
            "filters": [{"field": "name", "op": "eq", "value": "baseline"}],
        }
        dirty = {**clean, "filters": [{"field": "name", "op": "eq", "value": value}]}
        expected, _, _ = compile_query(db, hr, clean)
        actual, params, _ = compile_query(db, hr, dirty)
        assert actual == expected and "tenant_id=?" in actual
        assert value in params and hr["tenant_id"] in params


def test_one_thousand_catalog_edits_retain_values_and_read_contract(engine):
    _, (sa, _, hr, employee), eid, initial = engine
    rng = random.Random(20261208)
    with connection() as db:
        db.execute(
            "UPDATE employees SET metadata=? WHERE id=?",
            (json.dumps({"emergency_contact": "Retain this value"}), eid),
        )
        for turn in range(1000):
            current = catalog.current(db, sa["tenant_id"])
            company = current["company"]
            custom = next((f for f in company["fields"] if f["key"] == "emergency_contact"), None)
            if custom is None:
                company["fields"].append(
                    {
                        "id": "emergency_contact",
                        "key": "emergency_contact",
                        "label": "Emergency contact",
                        "type": "text",
                        "required": False,
                        "private": False,
                        "archived": False,
                        "storage": "metadata",
                    }
                )
            else:
                custom["archived"] = rng.choice([True, False])
                custom["label"] = rng.choice(["Emergency contact", "Emergency helper"])
            rng.shuffle(company["fields"])
            markdown = documents.company_markdown(company)
            resolutions = {f["label"]: f["id"] for f in company["fields"]}
            preview = configuration.preview(db, sa, markdown, current["rules_md"], resolutions)
            assert not preview["errors"] and not preview["compiled"]["questions"], (turn, preview)
            configuration.publish(
                db,
                sa,
                {
                    "company_md": markdown,
                    "rules_md": current["rules_md"],
                    "resolutions": resolutions,
                    "expected_version": current["version"],
                },
            )
            saved = catalog.current(db, sa["tenant_id"])
            parsed, _, questions, errors = documents.parse_company(
                saved["company_md"], saved["company"], resolutions
            )
            assert not questions and not errors
            assert [(f["id"], f["label"]) for f in parsed["fields"] if not f.get("archived")] == [
                (f["id"], f["label"]) for f in saved["company"]["fields"] if not f.get("archived")
            ]
            visible = {f["key"] for f in catalog.describe(db, hr)["fields"]}
            assert all(set(v["columns"]) <= visible for v in catalog.describe(db, hr)["views"])
            # Same employee golden read after every publish; isolated identity and stored data survive.
            assert query(db, employee, {"entity": "employees", "select": ["id", "name"]})[
                "rows"
            ] == [{"id": eid, "name": "Karthik Reddy"}]
            assert (
                json.loads(
                    db.execute("SELECT metadata FROM employees WHERE id=?", (eid,)).fetchone()[
                        "metadata"
                    ]
                )["emergency_contact"]
                == "Retain this value"
            )


def test_fifty_thousand_rows_export_and_column_archive(engine):
    _, (sa, _, hr, employee), eid, initial = engine
    with connection() as db:
        # Bulk SQL fixture avoids 50k password hashes while exercising the real scoped query/export.
        for i in range(50000):
            db.execute(
                "INSERT INTO employees(id,created_by,name,email,phone,client,track,status,tenant_id,metadata) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    f"scale-{i:05}",
                    hr["id"],
                    "=SUM(1,2)" if i == 0 else f"Person {i}",
                    f"scale{i}@example.org",
                    "9876543210",
                    "",
                    "",
                    "draft",
                    hr["tenant_id"],
                    "{}",
                ),
            )
        opened = views.open_view(db, hr, "employees")
        assert len(opened["rows"]) == 100
        csv, _ = views.export(db, hr, opened["id"], "csv")
        assert len(csv.splitlines()) == 50001
        assert b"'=SUM" in csv
        own = query(db, employee, {"entity": "employees", "select": ["id"], "limit": 50000})
        assert own["rows"] == [{"id": eid}]
        config = catalog.current(db, sa["tenant_id"])
        hidden = config["company_md"].replace("- Phone (text; required)\n", "")
        configuration.publish(
            db,
            sa,
            {
                "company_md": hidden,
                "rules_md": config["rules_md"],
                "expected_version": config["version"],
            },
        )
        after = views.read_view(db, hr, opened["id"])
        assert "phone" not in {c["key"] for c in after["columns"]}
        assert all("phone" not in row for row in after["rows"])
        assert b"Phone" not in views.export(db, hr, opened["id"], "csv")[0].splitlines()[0]
