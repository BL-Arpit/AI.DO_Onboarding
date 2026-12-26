"""SQLAlchemy persistence. Keep existing identity and employee tables, isolate new application state."""

import telemetry as obs


import json, secrets, time, hashlib
from pathlib import Path
from dotenv import load_dotenv
from fastapi import HTTPException
import sqlalchemy as sa
from sqlalchemy import (
    Table,
    Column as C,
    String as S,
    Text as T,
    Integer as I,
    BigInteger as B,
    LargeBinary as Bytes,
    select,
)

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env", override=False)


def config(name):
    data = json.loads((ROOT / "config" / f"{name}.json").read_text())
    if name == "company" and data["company"].get("instructions") == "@prompt:company":
        from prompts import PROMPTS
        data["company"]["instructions"] = PROMPTS["company"]
    return data


RUNTIME = config("runtime")
rules = config("blueprint")
defaults = config("company")


def require(test, message="Access denied", code=403):
    if not test:
        raise HTTPException(code, message)


def uid():
    return secrets.token_hex(16)


def sha(value):
    return hashlib.sha256(
        value if isinstance(value, bytes) else value.encode()
    ).hexdigest()


def now():
    return int(time.time())


def one(c, q):
    return c.execute(q).mappings().first()


def rows(c, q):
    return [dict(r) for r in c.execute(q).mappings()]


def decode(v):
    return json.loads(v) if isinstance(v, str) else v or {}


def key():
    return C("id", S, primary_key=True)


def tenant():
    return C("tenant", S, nullable=False)


def actor():
    return C("actor", S, nullable=False)


def payload():
    return C("payload", T, nullable=False)


def expires():
    return C("expires", B, nullable=False)


def scoped(t, a):
    return (t.c.actor == a["id"]) & (t.c.tenant == a["tenant"])


meta = sa.MetaData()


def table(name, *cols):
    return Table("aido_py_" + name, meta, *cols)


sessions = table(
    "sessions", key(), tenant(), actor(), C("version", I), C("csrf", S), expires()
)
states = table("oauth", key(), C("nonce", S), C("verifier", S), expires())
links = table("identities", key(), C("subject", S, unique=True))
threads = table(
    "threads",
    key(),
    tenant(),
    actor(),
    C("created", B, default=now),
    C("lease", B, default=0),
    C("run", S),
)
messages = table(
    "messages",
    C("seq", I, primary_key=True),
    tenant(),
    actor(),
    C("thread", S, index=True),
    C("role", S),
    payload(),
)
files = table(
    "files",
    key(),
    tenant(),
    actor(),
    C("filename", T),
    C("mime", S),
    C("content", Bytes),
    C("text", T),
    C("digest", S),
    C("created", B),
)
records = table(
    "records",
    key(),
    tenant(),
    C("entity", S),
    C("owner", S),
    C("version", I),
    C("archived", I),
    payload(),
)
settings = table("settings", key(), C("version", I), payload())
reviews = table(
    "reviews",
    key(),
    tenant(),
    actor(),
    C("status", S),
    C("revision", I),
    payload(),
    expires(),
)
audit = table(
    "audit", key(), tenant(), actor(), C("event", S), C("created", B), payload()
)
jobs = table(
    "jobs",
    key(),
    tenant(),
    actor(),
    C("recipient", S),
    C("status", S),
    C("created", B),
    payload(),
)


for table_, keys in [
    (records, "tenant entity archived"),
    (reviews, "tenant actor status expires"),
    (sessions, "expires"),
    (audit, "tenant created"),
    (jobs, "status created"),
    (files, "tenant actor created"),
    (threads, "tenant actor created"),
]:
    sa.Index("ix_" + table_.name + "_lookup", *(table_.c[k] for k in keys.split()))


def connect(url):
    if url.startswith(("postgres://", "postgresql://")):
        url = "postgresql+psycopg://" + url.split("://", 1)[1]
    return sa.create_engine(url, pool_pre_ping=True)


class Database:
    def __init__(self, url, existing=True):
        self.engine = connect(url)
        obs.instrument_sql(self.engine)
        names = set(sa.inspect(self.engine).get_table_names())
        if existing and "users" not in names:
            raise RuntimeError("Existing AI.DO database required. Check DATABASE_URL.")
        native = sa.MetaData()
        if not existing and "users" not in names:
            Table(
                "users",
                native,
                key(),
                C("tenant_id", S),
                C("email", S, unique=True),
                C("name", S),
                C("role", S),
                C("password", T),
                C("account_version", I, default=1),
                C("disabled", I, default=0),
                C("must_change", I, default=0),
            )
            native.create_all(self.engine)

        def reflect(name):
            return Table(name, native, autoload_with=self.engine)

        self.reset_runs = None
        for name in ("aido_py_reset_runs", "aido_reset_runs"):
            if name in names:
                candidate = reflect(name)
                if {"id", "tenant"} <= set(candidate.c.keys()):
                    self.reset_runs = candidate
                    break
        self.previous = (
            reflect("aido_agent_messages") if "aido_agent_messages" in names else None
        )
        self.earlier = reflect("chat_messages") if "chat_messages" in names else None
        self.prior_records = (
            reflect("aido_agent_records")
            if "aido_agent_records" in sa.inspect(self.engine).get_view_names()
            else None
        )
        self.users = reflect("users")
        self.employees = reflect("employees") if "employees" in names else None
        self.policy = reflect("policy_rules") if "policy_rules" in names else None
        self.identities = (
            reflect("user_identities") if "user_identities" in names else None
        )
        self.company = (
            reflect("aido_agent_company_settings")
            if "aido_agent_company_settings" in names
            else None
        )
        u = self.users.c
        self.tenant = "tenant_id" if "tenant_id" in u else "tenant"
        self.version = "account_version" if "account_version" in u else "version"
        if not {
            self.tenant,
            self.version,
            "password",
            "disabled",
            "must_change",
            "role",
            "email",
            "id",
            "name",
        } <= set(u.keys()):
            raise RuntimeError(
                "Unsupported user schema. Existing tables were preserved."
            )
        if self.employees is not None and not {
            "tenant_id",
            "version",
            "user_id",
            "fields",
            "deleted_at",
        } <= set(self.employees.c.keys()):
            raise RuntimeError("Unsupported employee schema.")
        if existing:
            if (
                "aido_py_threads" not in names
                or "created" not in reflect("aido_py_threads").c
            ):
                raise RuntimeError(
                    "Run python agent/migrate.py before starting the service."
                )
        else:
            meta.create_all(self.engine)

    def identity(self, r):
        return {**dict(r), "tenant": r[self.tenant], "version": r[self.version]}

    def company_config(self, c, t):
        row = one(c, select(settings).where(settings.c.id == t))
        if row:
            return decode(row.payload), row.version
        if self.company is not None:
            row = one(c, select(self.company).where(self.company.c.id == t))
            if row:
                return decode(row.config), row.revision
        return defaults, 1


def log(c, a, event, details):
    c.execute(
        audit.insert().values(
            id=uid(),
            tenant=a["tenant"],
            actor=a["id"],
            event=event,
            created=now(),
            payload=json.dumps(details),
        )
    )
