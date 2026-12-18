// Manage SQL storage, transactions and database layout selection.
import { DatabaseSync } from "node:sqlite";
import { mkdirSync } from "node:fs";
import { dirname } from "node:path";
import { randomUUID } from "node:crypto";
import { AsyncLocalStorage } from "node:async_hooks";
export const id = () => randomUUID();
export const fail = (status, message) => {
  throw Object.assign(new Error(message), { status });
};
const tables = [
  "CREATE TABLE IF NOT EXISTS tenants(id TEXT PRIMARY KEY,name TEXT NOT NULL,config TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 1)",
  "CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,tenant TEXT NOT NULL,email TEXT NOT NULL UNIQUE,name TEXT NOT NULL,role TEXT NOT NULL,password TEXT NOT NULL,must_change INTEGER NOT NULL DEFAULT 1,disabled INTEGER NOT NULL DEFAULT 0,version INTEGER NOT NULL DEFAULT 1,google_sub TEXT UNIQUE)",
  "CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY,user_id TEXT NOT NULL,csrf TEXT NOT NULL,expires BIGINT NOT NULL,account_version INTEGER NOT NULL)",
  "CREATE TABLE IF NOT EXISTS attempts(id TEXT PRIMARY KEY,subject TEXT NOT NULL,created BIGINT NOT NULL)",
  "CREATE TABLE IF NOT EXISTS records(id TEXT PRIMARY KEY,tenant TEXT NOT NULL,entity TEXT NOT NULL,owner TEXT,data TEXT NOT NULL,version INTEGER NOT NULL DEFAULT 1,archived INTEGER NOT NULL DEFAULT 0)",
  "CREATE TABLE IF NOT EXISTS blobs(id TEXT PRIMARY KEY,tenant TEXT NOT NULL,actor TEXT NOT NULL,owner TEXT,filename TEXT NOT NULL,mime TEXT NOT NULL,bytes BLOB NOT NULL,sha TEXT NOT NULL,text TEXT NOT NULL,created BIGINT NOT NULL)",
  "CREATE TABLE IF NOT EXISTS proposals(id TEXT PRIMARY KEY,tenant TEXT NOT NULL,actor TEXT NOT NULL,input TEXT NOT NULL,operation TEXT NOT NULL,epoch INTEGER NOT NULL,expires BIGINT NOT NULL,used INTEGER NOT NULL DEFAULT 0,result TEXT)",
  "CREATE TABLE IF NOT EXISTS threads(id TEXT PRIMARY KEY,tenant TEXT NOT NULL,actor TEXT NOT NULL,title TEXT NOT NULL,version INTEGER NOT NULL DEFAULT 1,lease BIGINT NOT NULL DEFAULT 0)",
  "CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY,thread TEXT NOT NULL,tenant TEXT NOT NULL,actor TEXT NOT NULL,role TEXT NOT NULL,content TEXT NOT NULL,cards TEXT NOT NULL,created BIGINT NOT NULL)",
  "CREATE TABLE IF NOT EXISTS audit(id TEXT PRIMARY KEY,tenant TEXT NOT NULL,actor TEXT NOT NULL,action TEXT NOT NULL,details TEXT NOT NULL,created BIGINT NOT NULL)",
  "CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,tenant TEXT NOT NULL,actor TEXT NOT NULL,kind TEXT NOT NULL,payload TEXT NOT NULL,status TEXT NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,available BIGINT NOT NULL,lease BIGINT NOT NULL DEFAULT 0,result TEXT)",
  "CREATE TABLE IF NOT EXISTS runs(hash TEXT PRIMARY KEY,session_hash TEXT NOT NULL,expires BIGINT NOT NULL)",
  "CREATE TABLE IF NOT EXISTS config_history(id TEXT PRIMARY KEY,tenant TEXT NOT NULL,revision INTEGER NOT NULL,config TEXT NOT NULL,created BIGINT NOT NULL)",
  "CREATE TABLE IF NOT EXISTS context_outbox(id TEXT PRIMARY KEY,tenant TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 1)",
  "CREATE TABLE IF NOT EXISTS legacy_archive(id TEXT PRIMARY KEY,source_table TEXT NOT NULL,payload TEXT NOT NULL)",
  "CREATE TABLE IF NOT EXISTS invites(hash TEXT PRIMARY KEY,user_id TEXT NOT NULL,expires BIGINT NOT NULL,used INTEGER NOT NULL DEFAULT 0)",
  "CREATE TABLE IF NOT EXISTS claims(hash TEXT PRIMARY KEY,invite_hash TEXT NOT NULL,csrf TEXT NOT NULL,expires BIGINT NOT NULL)",
  "CREATE TABLE IF NOT EXISTS oauth(hash TEXT PRIMARY KEY,nonce TEXT NOT NULL,verifier TEXT NOT NULL,expires BIGINT NOT NULL,invite_hash TEXT)",
  "CREATE INDEX IF NOT EXISTS record_scope ON records(tenant,entity,owner)",
  "CREATE INDEX IF NOT EXISTS message_scope ON messages(thread,actor,created)",
];
export class Store {
  constructor() {
    this.context = new AsyncLocalStorage();
    this.tail = Promise.resolve();
  }
  async locked(fn) {
    if (this.pool || this.context.getStore() === this) return fn();
    let release;
    const before = this.tail;
    this.tail = new Promise((r) => (release = r));
    await before;
    try {
      return await this.context.run(this, fn);
    } finally {
      release();
    }
  }
  async open(
    path,
    {
      layout = process.env.DATABASE_LAYOUT || "auto",
      inspectOnly = false,
    } = {},
  ) {
    if (/^postgres(ql)?:/.test(path)) {
      const { Pool } = await import("pg");
      this.pool = new Pool({ connectionString: path, max: 8 });
    } else {
      if (!inspectOnly && path !== ":memory:")
        mkdirSync(dirname(path), { recursive: true, mode: 0o700 });
      this.db = new DatabaseSync(path, { readOnly: inspectOnly });
      if (!inspectOnly)
        this.db.exec(
          "PRAGMA foreign_keys=ON; PRAGMA journal_mode=WAL; PRAGMA busy_timeout=10000;",
        );
    }
    const columns = this.pool
      ? await this.rawAll(
          "SELECT column_name name FROM information_schema.columns WHERE table_schema='public' AND table_name='users'",
        )
      : this.db.prepare("PRAGMA table_info(users)").all();
    const names = new Set(columns.map((c) => c.name));
    const canonical = ["tenant", "version", "must_change", "google_sub"].every(
      (k) => names.has(k),
    );
    if (columns.length && !canonical) {
      const { LegacyAdapter } = await import("./legacy-store.js");
      try {
        const adapter = await LegacyAdapter.inspect(this);
        if (!inspectOnly) {
          const policy = await adapter.policyDiagnostics();
          console.info(
            `Existing database: policy_rules layout=${policy.layout}; rules=${policy.rule_count}; untranslated=${policy.blocked_untranslated_rules}.`,
          );
          if (policy.blocked_untranslated_rules)
            console.warn(
              "Untranslated policy conditions remain blocked. Run scripts/check-existing-db.mjs for schema diagnostics; original rules are unchanged.",
            );
          await adapter.initialize(tables);
        }
        this.legacy = adapter;
        this.layout = "existing";
        return this;
      } catch (error) {
        await this.close();
        throw error;
      }
    }
    if (layout === "existing") {
      await this.close();
      fail(
        500,
        columns.length
          ? "This database is not the supported existing AI.DO schema. No source tables were changed."
          : "No existing AI.DO users/employees tables found. Check DATABASE_URL; a new database is not required.",
      );
    }
    this.layout = "canonical";
    if (!inspectOnly)
      for (const sql of tables)
        await this.rawRun(sql.replace(" BLOB ", " BYTEA "));
    return this;
  }
  sql(sql) {
    let i = 0;
    return this.pool ? sql.replace(/\?/g, () => "$" + ++i) : sql;
  }
  async rawAll(sql, ...params) {
    if (this.pool) return (await this.pool.query(this.sql(sql), params)).rows;
    return this.db.prepare(sql).all(...params);
  }
  async rawOne(sql, ...params) {
    return (await this.rawAll(sql, ...params))[0] || null;
  }
  async rawRun(sql, ...params) {
    if (this.pool)
      return (await this.pool.query(this.sql(sql), params)).rowCount;
    return Number(this.db.prepare(sql).run(...params).changes);
  }
  async all(sql, ...params) {
    return this.locked(() =>
      this.rawAll(this.legacy ? this.legacy.rewrite(sql) : sql, ...params),
    );
  }
  async one(sql, ...params) {
    return (await this.all(sql, ...params))[0] || null;
  }
  async run(sql, ...params) {
    if (this.legacy) return (await this.batch([{ sql, params }]))[0];
    return this.locked(() => this.rawRun(sql, ...params));
  }
  async batch(statements) {
    return this.locked(async () => {
      const client = this.pool ? await this.pool.connect() : null;
      const all = async (sql, params = []) =>
        client
          ? (await client.query(this.sql(sql), params)).rows
          : this.db.prepare(sql).all(...params);
      const run = async (sql, params = []) =>
        client
          ? (await client.query(this.sql(sql), params)).rowCount
          : Number(this.db.prepare(sql).run(...params).changes);
      const io = {
        all,
        run,
        one: async (sql, params = []) => (await all(sql, params))[0] || null,
        pending: [],
        fileLinks: [],
        taskLinks: [],
        auditTargets: new Set(),
        actor: null,
      };
      const guard = statements.find((s) =>
        /^SELECT id FROM users WHERE id=\? AND tenant=\? AND role=\?/i.test(
          s.sql,
        ),
      );
      if (guard)
        io.actor = {
          id: guard.params[0],
          tenant: guard.params[1],
          role: guard.params[2],
        };
      try {
        if (client) await client.query("BEGIN");
        else this.db.exec("BEGIN IMMEDIATE");
        if (client && this.legacy)
          await client.query("SELECT pg_advisory_xact_lock(652514113)");
        const results = [];
        for (const statement of statements) {
          let n;
          if (this.legacy)
            n = await this.legacy.execute(
              statement.sql,
              statement.params || [],
              io,
            );
          else
            n = /^\s*SELECT/i.test(statement.sql)
              ? (await all(statement.sql, statement.params || [])).length
              : await run(statement.sql, statement.params || []);
          if (statement.expect !== undefined && n !== statement.expect)
            fail(409, "State changed. Prepare a fresh proposal.");
          results.push(n);
        }
        if (this.legacy) await this.legacy.flush(io);
        if (client) await client.query("COMMIT");
        else this.db.exec("COMMIT");
        return results;
      } catch (e) {
        if (client) await client.query("ROLLBACK");
        else this.db.exec("ROLLBACK");
        throw e;
      } finally {
        client?.release();
      }
    });
  }
  recordId(entity, key) {
    return this.legacy ? this.legacy.recordId(entity, key) : key;
  }
  async readPolicy(actor, entity) {
    return this.legacy ? this.legacy.readPolicy(actor, entity) : null;
  }
  async authorizeOperation(actor, operation, record, input) {
    return this.legacy?.authorizeOperation(actor, operation, record, input);
  }
  async allowedOperation(actor, key, spec) {
    return this.legacy ? this.legacy.allowedOperation(actor, key, spec) : true;
  }
  async redactRecord(actor, record) {
    return this.legacy ? this.legacy.redact(actor, record) : record;
  }
  async assertFileRead(actor, blob) {
    return this.legacy?.assertFileRead(actor, blob);
  }
  async audit(actor, action, details = {}) {
    await this.run(
      "INSERT INTO audit VALUES(?,?,?,?,?,?)",
      id(),
      actor.tenant,
      actor.id,
      action,
      JSON.stringify(details),
      Date.now(),
    );
  }
  async close() {
    if (this.pool) await this.pool.end();
    else this.db?.close();
  }
}
