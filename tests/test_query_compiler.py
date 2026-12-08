"""Phase 6: Property tests for the structured query compiler."""

from hypothesis import given, settings
from hypothesis import strategies as st

from app.engine.query_compiler import compile_read_query, execute_read_query
from app.repositories.database import connection, initialize


@given(
    injection=st.text(min_size=6, max_size=80),
    role=st.sampled_from(["super_admin", "owner", "hr_admin", "employee"]),
)
@settings(max_examples=25, deadline=None)
def test_compiled_query_always_has_tenant_predicate_and_parameterizes_values(tmp_path_factory, injection, role):
    import os
    tmp = tmp_path_factory.mktemp("qc")
    os.environ["DATABASE_PATH"] = str(tmp / "qc.sqlite")
    initialize()
    actor = {"id": "u1", "role": role, "tenant_id": "tenant_xyz", "must_change": False}
    plan = {
        "entity": "employee",
        "select": ["name", "email"],
        "filters": [{"field": "name", "op": "like", "value": injection}],
        "limit": 10,
    }
    with connection() as db:
        sql, params, _, _ = compile_read_query(plan, actor, db)
    assert "tenant_id=?" in sql
    assert "tenant_xyz" in params
    assert injection not in sql


def test_pii_fields_are_masked_for_hr_admin(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "pii.sqlite"))
    initialize()
    with connection() as db:
        db.execute(
            "INSERT INTO meta_fields(id,tenant_id,entity_key,key,label,field_type,required,pii,enum_json,validation_json,searchable,archived,storage,sort_order,created_at) VALUES('f1','default','employee','bank_account_number','Bank account','text',0,1,'[]','{}',0,0,'json',10,0)"
        )
        db.execute(
            "INSERT INTO users(id,email,name,role,password,tenant_id) VALUES('u_hr','hr@x.com','HR','hr_admin','x','default')"
        )
        db.execute(
            "INSERT INTO employees(id,user_id,created_by,name,email,phone,client,track,status,tenant_id,metadata) VALUES('e1','u_hr','u_hr','Alice','a@x.com','9999999999','','onboard','draft','default','{\"bank_account_number\":\"SECRET123\"}')"
        )
        hr_actor = {"id": "u_hr", "role": "hr_admin", "tenant_id": "default", "must_change": False}
        rows = execute_read_query({"entity": "employee", "select": ["name", "bank_account_number"]}, hr_actor, db)
        assert rows == [{"name": "Alice"}]
        owner_actor = {"id": "u_own", "role": "owner", "tenant_id": "default", "must_change": False}
        rows_owner = execute_read_query({"entity": "employee", "select": ["name", "bank_account_number"]}, owner_actor, db)
        assert rows_owner == [{"name": "Alice", "bank_account_number": "SECRET123"}]
