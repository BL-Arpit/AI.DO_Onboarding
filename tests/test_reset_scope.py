"""Check mixed legacy ownership schemas without contacting a live database."""
import pytest
import sqlalchemy as sa
from reset_db import reset

def test_mixed_reset(monkeypatch):
    monkeypatch.setenv("AIDO_RESET_CONFIRM","PURGE_KEEP_SUPER_ADMIN")
    monkeypatch.setenv("AIDO_RESET_ID","reset-"+"d"*32)
    monkeypatch.setenv("SUPER_ADMIN_EMAIL","admin@example.org")
    with sa.create_engine("sqlite://").begin() as c:
        run=c.exec_driver_sql
        run("create table users(id text primary key,tenant_id text,email text,role text,disabled integer)")
        run("insert into users values ('a','one','admin@example.org','super_admin',0),('b','one','b','employee',0),('c','two','c','employee',0)")
        for name,col,values in [
            ("chat_messages","tenant_id text", "('one'),('two')"),
            ("pending_actions","tenant text","('one'),('two')"),
            ("document_previews","owner_id text references users(id)","('b'),('c')"),
            ("chat_conversations","user_id text","('b'),('c')")]:
            run(f"create table {name} ({col})")
            run(f"insert into {name} values {values}")
        run("create table imports(other text)")
        run("insert into imports values ('unknown')")
        with pytest.raises(RuntimeError,match="imports"):
            reset(c)
        assert run("select count(*) from chat_messages").scalar()==2
        run("delete from imports")
        reset(c,preview=True)
        assert run("select count(*) from users").scalar()==3
        reset(c)
        assert set(run("select id from users").scalars())=={"a","c"}
        for name,expected in [("chat_messages","two"),("pending_actions","two"),("document_previews","c"),("chat_conversations","c")]:
            assert run(f"select * from {name}").scalars().all()==[expected]
        run("insert into chat_messages values ('one')")
        reset(c)
        assert run("select count(*) from chat_messages").scalar()==2
