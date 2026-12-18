// Regression tests for existing — Exercise compatibility with existing business tables.
import test from "node:test";
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { readFileSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { Store } from "../src/store.js";
import { Engine } from "../src/engine.js";
import { passwordHash, matches } from "../src/auth.js";
async function world(t, oldPolicy = false) {
  const dir = mkdtempSync(join(tmpdir(), "aido-existing-")),
    path = process.env.EXISTING_TEST_URL || join(dir, "old.sqlite");
  let db;
  if (process.env.EXISTING_TEST_URL) {
    if (process.env.ALLOW_TEST_DATABASE_RESET !== "yes")
      throw Error(
        "EXISTING_TEST_URL must be an isolated disposable database; set ALLOW_TEST_DATABASE_RESET=yes explicitly.",
      );
    const { Pool } = await import("pg");
    const pool = new Pool({ connectionString: path });
    const query = (sql, params = []) => {
      let i = 0;
      return pool.query(
        sql.replace(/\?/g, () => "$" + ++i),
        params,
      );
    };
    db = {
      exec: (sql) => query(sql),
      run: (sql, ...a) => query(sql, a),
      all: async (sql) => (await query(sql)).rows,
      close: () => pool.end(),
    };
    await db.exec("DROP SCHEMA public CASCADE; CREATE SCHEMA public");
    await db.exec(
      readFileSync(
        new URL("fixtures/existing-postgres.sql", import.meta.url),
        "utf8",
      ),
    );
  } else {
    const native = new DatabaseSync(path);
    db = {
      exec: (sql) => native.exec(sql),
      run: (sql, ...a) => native.prepare(sql).run(...a),
      all: (sql) => native.prepare(sql).all(),
      close: () => native.close(),
    };
    await db.exec(
      readFileSync(
        new URL("fixtures/existing-sqlite.sql", import.meta.url),
        "utf8",
      ),
    );
  }

  if (oldPolicy) {
    await db.exec("DROP TABLE policy_rules; DROP TABLE config_versions");
    for (const name of ["policy_rules", "config_versions"])
      await db.exec(
        JSON.parse(
          readFileSync(
            new URL("fixtures/antigravity-schema.json", import.meta.url),
            "utf8",
          ),
        ).tables.find((sql) => sql.includes(" " + name + " ")),
      );
  }
  const password = await passwordHash("existing-password-123");
  await db.run(
    "INSERT INTO tenants VALUES(?,?,?,?,?)",
    "company",
    "Old Company",
    JSON.stringify({
      address: "Synthetic Street",
      signatory: "Test Signatory",
    }),
    1,
    1,
  );
  for (const role of ["owner", "hr_admin", "employee"])
    await db.run(
      "INSERT INTO users(id,email,name,role,password,tenant_id) VALUES(?,?,?,?,?,?)",
      role,
      role + "@test.example",
      role,
      role,
      password,
      "company",
    );
  await db.run(
    "INSERT INTO employees(id,user_id,created_by,name,email,phone,client,track,status,tenant_id) VALUES(?,?,?,?,?,?,?,?,?,?)",
    "old-e",
    "employee",
    "hr_admin",
    "Old Name",
    "employee@test.example",
    "9999999999",
    "",
    "onboard",
    "draft",
    "company",
  );
  await db.run(
    "INSERT INTO documents(id,employee_id,kind,classification,extraction) VALUES(?,?,?,?,?)",
    "old-d",
    "old-e",
    "PAN_CARD",
    "{}",
    JSON.stringify({
      status: "partial",
      extracted_data: { name: "Old Name", pan_number: "ABCDE1234F" },
    }),
  );
  await db.run(
    "INSERT INTO document_uploads VALUES(?,?)",
    "old-d",
    Buffer.from("original bytes"),
  );
  for (const [i, p] of JSON.parse(
    readFileSync(
      new URL("fixtures/existing-policy.json", import.meta.url),
      "utf8",
    ),
  ).entries()) {
    if (oldPolicy)
      await db.run(
        "INSERT INTO policy_rules(id,tenant_id,role,resource,action,scope,effect,conditions_json) VALUES(?,?,?,?,?,?,?,?)",
        String(i),
        "company",
        p.role,
        p.resource === "employees" ? "employee" : p.resource,
        p.action,
        p.scope === "self" ? "self" : "all",
        "allow",
        "{}",
      );
    else
      await db.run(
        "INSERT INTO policy_rules VALUES(?,?,?,?,?,?)",
        "company",
        String(i),
        p.role,
        p.resource,
        p.action,
        JSON.stringify(p),
      );
  }
  const schema = process.env.EXISTING_TEST_URL
    ? []
    : await db.all(
        "SELECT name,sql FROM sqlite_master WHERE type='table' ORDER BY name",
      );
  await db.close();
  const s = await new Store().open(path, { layout: "existing" }),
    e = new Engine(s);
  t.after(async () => {
    await s.close();
    rmSync(dir, { recursive: true, force: true });
  });
  const a = await s.one("SELECT * FROM users WHERE id=?", "hr_admin");
  return { s, e, a, path, password, schema };
}
async function apply(w, op, input) {
  const p = await w.e.propose(w.a, op, input);
  return w.e.confirm(w.a, p.proposal);
}
test("existing tables and credentials remain authoritative on startup", async (t) => {
  const w = await world(t);
  assert.equal(w.s.layout, "existing");
  assert.equal(
    (await w.s.one("SELECT * FROM users WHERE id=?", "employee")).password,
    w.password,
  );
  assert(await matches("existing-password-123", w.password));
  assert.equal(
    (await w.e.read(w.a, "employees", "employees:old-e")).name,
    "Old Name",
  );
  assert.equal(
    Buffer.from(
      (await w.s.one("SELECT * FROM blobs WHERE id=?", "doc:old-d")).bytes,
    ).toString(),
    "original bytes",
  );
  const schema = process.env.EXISTING_TEST_URL
    ? []
    : await w.s.rawAll(
        "SELECT name,sql FROM sqlite_master WHERE type='table' ORDER BY name",
      );
  for (const row of w.schema)
    assert.deepEqual(
      schema.find((x) => x.name === row.name),
      row,
    );
  assert(!schema.some((x) => x.name === "records"));
  await w.s.rawRun(
    "UPDATE employees SET name=? WHERE id=?",
    "Changed outside runtime",
    "old-e",
  );
  assert.equal(
    (await w.e.read(w.a, "employees", "employees:old-e")).name,
    "Changed outside runtime",
  );
});
test("confirmed employee updates and creates write native rows", async (t) => {
  const w = await world(t);
  await apply(w, "employee.update", {
    id: "employees:old-e",
    version: 1,
    changes: { name: "Updated Native" },
  });
  assert.equal(
    (await w.s.rawOne("SELECT * FROM employees WHERE id=?", "old-e")).name,
    "Updated Native",
  );
  await apply(w, "employee.create", {
    values: {
      name: "New Native",
      email: "new@test.example",
      phone: "9999999998",
    },
  });
  const row = await w.s.rawOne(
    "SELECT * FROM employees WHERE email=?",
    "new@test.example",
  );
  assert(row);
  assert(!row.id.startsWith("employees:"));
  assert.equal(
    (
      await w.s.rawOne(
        "SELECT * FROM users WHERE email=?",
        "employee@test.example",
      )
    ).password,
    w.password,
  );
});
test("native policy denial and stale writes fail without data loss", async (t) => {
  const w = await world(t);
  const p = await w.e.propose(w.a, "employee.update", {
    id: "employees:old-e",
    version: 1,
    changes: { name: "Stale" },
  });
  await w.s.rawRun(
    "UPDATE employees SET version=version+1 WHERE id=?",
    "old-e",
  );
  await assert.rejects(w.e.confirm(w.a, p.proposal));
  assert.equal(
    (await w.s.rawOne("SELECT name FROM employees WHERE id=?", "old-e")).name,
    "Old Name",
  );
  await w.s.rawRun(
    "DELETE FROM policy_rules WHERE role='hr_admin' AND resource='employees' AND action='update'",
  );
  await assert.rejects(
    w.e.propose(w.a, "employee.update", {
      id: "employees:old-e",
      version: 1,
      changes: { name: "Denied" },
    }),
  );
});
test("incompatible schema fails before support table creation", async () => {
  const dir = mkdtempSync(join(tmpdir(), "aido-bad-")),
    path = join(dir, "db");
  const db = new DatabaseSync(path);
  db.exec("CREATE TABLE users(id TEXT,password TEXT)");
  db.close();
  await assert.rejects(
    new Store().open(path, { layout: "existing" }),
    /preflight/,
  );
  const check = new DatabaseSync(path);
  assert.equal(
    check
      .prepare(
        "SELECT count(*) n FROM sqlite_master WHERE name LIKE 'aido_agent_%'",
      )
      .get().n,
    0,
  );
  check.close();
  rmSync(dir, { recursive: true, force: true });
});
test("native document upload stores bytes and corrected fields in the original tables", async (t) => {
  const w = await world(t);
  w.a = await w.s.one("SELECT * FROM users WHERE id=?", "employee");
  await w.s.run(
    "INSERT INTO blobs VALUES(?,?,?,?,?,?,?,?,?,?)",
    "new-blob",
    "company",
    "employee",
    null,
    "new.pdf",
    "application/pdf",
    Buffer.from("%PDF-new"),
    "synthetic-sha",
    "OCR text",
    Date.now(),
  );
  await apply(w, "document.attach", {
    id: "employees:old-e",
    version: 1,
    blob_id: "new-blob",
    kind: "AADHAAR_CARD",
    fields: { name: "Old Name", aadhaar_number: "123456789012" },
  });
  const doc = await w.s.rawOne(
    "SELECT * FROM documents WHERE kind='AADHAAR_CARD'",
  );
  assert(doc);
  assert.equal(
    Buffer.from(
      (
        await w.s.rawOne(
          "SELECT content FROM document_uploads WHERE doc_id=?",
          doc.id,
        )
      ).content,
    ).toString(),
    "%PDF-new",
  );
  assert.equal(
    JSON.parse(
      (await w.s.rawOne("SELECT fields FROM employees WHERE id='old-e'"))
        .fields,
    ).AADHAAR_CARD.name,
    "Old Name",
  );
  assert.equal(
    await w.s.rawOne(
      "SELECT id FROM aido_agent_staged_blobs WHERE id=?",
      "new-blob",
    ),
    null,
  );
});
test("requests and workflows keep their native storage", async (t) => {
  const w = await world(t),
    hr = w.a;
  w.a = await w.s.one("SELECT * FROM users WHERE id=?", "employee");
  await apply(w, "request.create", {
    employee_id: "employees:old-e",
    version: 1,
    message: "Correct phone",
    changes: { phone: "555" },
  });
  const native = await w.s.rawOne("SELECT * FROM employee_requests");
  assert.equal(native.employee_id, "old-e");
  w.a = hr;
  await apply(w, "request.approve", {
    id: "requests:" + native.id,
    version: 1,
    note: "Checked",
  });
  assert.equal(
    (await w.s.rawOne("SELECT phone FROM employees WHERE id='old-e'")).phone,
    "555",
  );
  const row = await w.e.read(hr, "employees", "employees:old-e");
  await apply(w, "workflow.start", {
    id: row.id,
    version: row.version,
    definition: "onboarding",
  });
  assert.equal(
    (await w.s.rawOne("SELECT * FROM workflow_instances")).record_id,
    "old-e",
  );
  assert((await w.s.rawAll("SELECT * FROM workflow_tasks")).length > 0);
});
test("generated offer files and original native IDs remain in place", async (t) => {
  const w = await world(t);
  await w.s.rawRun("UPDATE employees SET status='onboarded' WHERE id='old-e'");
  const terms = {
    designation: "Engineer",
    department: "IT",
    work_location: "Test City",
    reporting_manager: "Manager",
    joining_date: "2027-01-01",
    valid_until: "2099-01-01",
    employment_type: "full_time",
    currency: "INR",
    compensation: [{ label: "Base", annual_amount: 100000 }],
    notice_period: "30 days",
  };
  await apply(w, "offer.generate", {
    employee_id: "employees:old-e",
    employee_version: 1,
    terms,
  });
  const offer = await w.s.rawOne("SELECT * FROM offer_letters");
  assert.equal(offer.employee_id, "old-e");
  assert.equal(
    (await w.s.rawAll("SELECT * FROM offer_files WHERE offer_id=?", offer.id))
      .length,
    2,
  );
  assert.equal(
    (await w.s.rawAll("SELECT * FROM aido_agent_staged_blobs")).length,
    0,
  );
  assert.equal((await w.e.query(w.a, "offers"))[0].id, "offers:" + offer.id);
});

test("older scope/effect policy schema starts and preserves rules and rows", async (t) => {
  const w = await world(t, true);
  assert.equal(
    (await w.e.read(w.a, "employees", "employees:old-e")).name,
    "Old Name",
  );
  await apply(w, "employee.update", {
    id: "employees:old-e",
    version: 1,
    changes: { name: "Old schema update" },
  });
  assert.equal(
    (await w.s.rawOne("SELECT name FROM employees WHERE id='old-e'")).name,
    "Old schema update",
  );
  const columns = w.s.legacy.columns.get("policy_rules");
  assert(columns.has("conditions_json"));
  assert(!columns.has("spec"));
  assert.equal(
    (await w.s.rawOne("SELECT conditions_json FROM policy_rules WHERE id='0'"))
      .conditions_json,
    "{}",
  );
  const employee = await w.s.one("SELECT * FROM users WHERE id='employee'");
  const scope = await w.s.readPolicy(employee, "employees");
  assert(scope({ id: "employees:old-e", owner: "employee" }));
  assert(!scope({ id: "employees:other", owner: "other" }));
});
test("older explicit denies override allows in reads, writes and catalog", async (t) => {
  const w = await world(t, true);
  await w.s.rawRun(
    "INSERT INTO policy_rules(id,tenant_id,role,resource,action,scope,effect,conditions_json) VALUES('deny','company','hr_admin','employee','update','all','deny','{}')",
  );
  await assert.rejects(
    w.e.propose(w.a, "employee.update", {
      id: "employees:old-e",
      version: 1,
      changes: { name: "Denied" },
    }),
  );
  assert(
    !(await w.e.catalog(w.a)).operations.some(
      (o) => o.id === "employee.update",
    ),
  );
  await w.s.rawRun("UPDATE policy_rules SET action='read' WHERE id='deny'");
  await assert.rejects(w.e.read(w.a, "employees", "employees:old-e"));
  assert.equal(
    (await w.s.rawOne("SELECT name FROM employees WHERE id='old-e'")).name,
    "Old Name",
  );
});
test("untranslated legacy predicates do not silently grant access", async (t) => {
  const w = await world(t, true);
  await w.s.rawRun(
    "UPDATE policy_rules SET conditions_json=? WHERE resource='employee' AND action='read' AND role='hr_admin'",
    JSON.stringify({ unknown_predicate: true }),
  );
  await assert.rejects(w.e.read(w.a, "employees", "employees:old-e"));
  assert.equal(
    (
      await w.s.rawOne(
        "SELECT conditions_json FROM policy_rules WHERE resource='employee' AND action='read' AND role='hr_admin'",
      )
    ).conditions_json,
    '{"unknown_predicate":true}',
  );
});
