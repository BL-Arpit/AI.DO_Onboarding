// Regression tests for engine — Expose authorized record queries, proposals and exports.
import test from "node:test";
import assert from "node:assert/strict";
import { Store, id } from "../src/store.js";
import { Engine, defaults, blueprint, validateConfig } from "../src/engine.js";
import { hash, passwordHash } from "../src/auth.js";
import {
  runJob,
  exportTable,
  workbook,
  ocr,
  mimeOf,
} from "../src/connectors.js";
import { tool } from "../src/tools.js";
import { createServer } from "../src/server.js";
import XLSX from "xlsx";
const PASSWORD = "synthetic-password-123";
async function world(database = ":memory:") {
  const s = await new Store().open(database);
  const tenant = id();
  await s.run(
    "INSERT INTO tenants VALUES(?,?,?,1)",
    tenant,
    "Synthetic",
    JSON.stringify(defaults),
  );
  const actors = {};
  for (const role of [
    "super_admin",
    "owner",
    "hr_admin",
    "operation",
    "employee",
  ]) {
    const u = {
      id: id(),
      tenant,
      name: role,
      email: role + "@test.example",
      role,
      password: await passwordHash(PASSWORD),
      version: 1,
      must_change: 0,
      disabled: 0,
    };
    await s.run(
      "INSERT INTO users(id,tenant,name,email,role,password,must_change) VALUES(?,?,?,?,?,?,0)",
      u.id,
      tenant,
      u.name,
      u.email,
      u.role,
      u.password,
    );
    actors[role] = u;
  }
  return { s, e: new Engine(s), a: actors, tenant };
}
async function apply(w, actor, op, input) {
  const p = await w.e.propose(actor, op, input);
  return w.e.confirm(actor, p.proposal);
}
async function employee(w) {
  const p = await apply(w, w.a.hr_admin, "employee.create", {
    values: {
      name: "Test Person",
      email: w.a.employee.email,
      phone: "9999999999",
    },
  });
  return p.changes.find((c) => c.entity === "employees").after;
}
async function blob(w, actor, bytes = Buffer.from("%PDF-" + id())) {
  const key = id();
  await w.s.run(
    "INSERT INTO blobs VALUES(?,?,?,?,?,?,?,?,?,?)",
    key,
    w.tenant,
    actor.id,
    null,
    "synthetic.pdf",
    "application/pdf",
    bytes,
    hash(bytes),
    "Synthetic OCR",
    Date.now(),
  );
  return key;
}
async function attach(w, row, kind, name = "Test Person") {
  const b = await blob(w, w.a.employee);
  await apply(w, w.a.employee, "document.attach", {
    id: row.id,
    version: row.version,
    blob_id: b,
    kind,
    fields: { name },
  });
  return w.e.read(w.a.hr_admin, "employees", row.id);
}

test("operations are declarative and proposals do not commit", async () => {
  const w = await world();
  try {
    const p = await w.e.propose(w.a.hr_admin, "employee.create", {
      values: { name: "New Person", email: "new@example.org", phone: "123" },
    });
    assert.equal((await w.e.query(w.a.hr_admin, "employees")).length, 0);
    assert.equal((await w.s.all("SELECT * FROM jobs")).length, 0);
    const r = await w.e.confirm(w.a.hr_admin, p.proposal);
    assert.equal(r.applied, true);
    assert.equal((await w.e.query(w.a.hr_admin, "employees")).length, 1);
    await assert.rejects(w.e.confirm(w.a.hr_admin, p.proposal));
    assert.equal(
      blueprint.operations["employee.create"].steps[0].command,
      "account.invite",
    );
  } finally {
    await w.s.close();
  }
});
test("entire onboarding workflow enforces distinct documents and checker separation", async () => {
  const w = await world();
  try {
    let row = await employee(w);
    await assert.rejects(
      w.e.propose(w.a.employee, "onboarding.submit", {
        id: row.id,
        version: row.version,
      }),
    );
    for (const kind of ["PAN_CARD", "AADHAAR_CARD", "CHEQUE"])
      row = await attach(w, row, kind);
    await apply(w, w.a.employee, "onboarding.submit", {
      id: row.id,
      version: row.version,
    });
    row = await w.e.read(w.a.hr_admin, "employees", row.id);
    assert.equal(row.status, "submitted");
    await apply(w, w.a.operation, "onboarding.onboard", {
      id: row.id,
      version: row.version,
    });
    assert.equal(
      (await w.e.read(w.a.hr_admin, "employees", row.id)).status,
      "onboarded",
    );
  } finally {
    await w.s.close();
  }
});
test("tenant and self scopes, protected fields and stale plans cannot be bypassed", async () => {
  const w = await world();
  try {
    const row = await employee(w);
    await assert.rejects(
      w.e.read({ ...w.a.employee, id: "other" }, "employees", row.id),
    );
    await assert.rejects(
      w.e.read({ ...w.a.hr_admin, tenant: "other" }, "employees", row.id),
    );
    await assert.rejects(
      w.e.propose(w.a.employee, "employee.update", {
        id: row.id,
        version: row.version,
        changes: { status: "onboarded" },
      }),
    );
    const p = await w.e.propose(w.a.hr_admin, "employee.update", {
      id: row.id,
      version: row.version,
      changes: { phone: "111" },
    });
    await apply(w, w.a.hr_admin, "employee.update", {
      id: row.id,
      version: row.version,
      changes: { phone: "222" },
    });
    await assert.rejects(w.e.confirm(w.a.hr_admin, p.proposal));
    await assert.rejects(
      w.e.propose(w.a.employee, "invite.owner", {
        name: "X",
        email: "x@test.example",
      }),
    );
  } finally {
    await w.s.close();
  }
});
test("declarative requirement changes alter behavior without Python changes", async () => {
  const w = await world();
  try {
    let row = await employee(w);
    const config = structuredClone(defaults);
    config.documents = [{ id: "custom", minimum: 1, types: ["CUSTOM_PROOF"] }];
    const current = await w.e.config(w.a.owner);
    await apply(w, w.a.owner, "configuration.publish", {
      config,
      expected_revision: current.revision,
    });
    row = await attach(w, row, "CUSTOM_PROOF");
    await apply(w, w.a.employee, "onboarding.submit", {
      id: row.id,
      version: row.version,
    });
    assert.equal(
      (await w.e.read(w.a.hr_admin, "employees", row.id)).status,
      "submitted",
    );
  } finally {
    await w.s.close();
  }
});
test("evidence duplicates, submitted corrections and maker self approval fail", async () => {
  const w = await world();
  try {
    let row = await employee(w);
    const b = await blob(w, w.a.hr_admin);
    await apply(w, w.a.hr_admin, "document.attach", {
      id: row.id,
      version: row.version,
      blob_id: b,
      kind: "PAN_CARD",
      fields: { name: "Test Person" },
    });
    row = await w.e.read(w.a.hr_admin, "employees", row.id);
    await assert.rejects(
      w.e.propose(w.a.hr_admin, "document.attach", {
        id: row.id,
        version: row.version,
        blob_id: b,
        kind: "AADHAAR_CARD",
        fields: { name: "Test Person" },
      }),
    );
    for (const kind of ["AADHAAR_CARD", "CHEQUE"])
      row = await attach(w, row, kind);
    await apply(w, w.a.employee, "onboarding.submit", {
      id: row.id,
      version: row.version,
    });
    const evidence = (await w.e.query(w.a.hr_admin, "evidence"))[0];
    await assert.rejects(
      w.e.propose(w.a.employee, "document.correct", {
        id: evidence.id,
        version: evidence.version,
        fields: { name: "Other" },
      }),
    );
  } finally {
    await w.s.close();
  }
});
test("Excel staging imports valid rows atomically and master export includes evidence", async () => {
  const w = await world();
  try {
    const bytes = exportTable(
      [{ name: "Imported", email: "imported@test.example", phone: "00123" }],
      ["name", "email", "phone"],
    );
    const parsed = workbook(bytes, defaults.fields);
    const key = id();
    await w.s.run(
      "INSERT INTO blobs VALUES(?,?,?,?,?,?,?,?,?,?)",
      key,
      w.tenant,
      w.a.hr_admin.id,
      null,
      "bulk.xlsx",
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      bytes,
      hash(bytes),
      JSON.stringify(parsed),
      Date.now(),
    );
    await apply(w, w.a.hr_admin, "employee.bulk_create", { blob_id: key });
    assert.equal((await w.e.query(w.a.hr_admin, "employees")).length, 1);
    const book = XLSX.read(await w.e.export(w.a.hr_admin, "employees", true), {
      type: "buffer",
    });
    assert.equal(
      XLSX.utils.sheet_to_json(book.Sheets.Master)[0].phone,
      "00123",
    );
    await assert.rejects(w.e.export(w.a.employee, "employees", true));
  } finally {
    await w.s.close();
  }
});
test("offer render, delivery, signed copy, verification are separate operations", async () => {
  const w = await world();
  try {
    const row = await employee(w);
    const current = await w.e.config(w.a.owner),
      config = structuredClone(current.config);
    config.company.address = "Synthetic Street";
    config.company.signatory = "Test Signatory";
    await apply(w, w.a.owner, "configuration.publish", {
      config,
      expected_revision: current.revision,
    });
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
    await apply(w, w.a.hr_admin, "offer.generate", {
      employee_id: row.id,
      employee_version: row.version,
      terms,
    });
    let offer = (await w.e.query(w.a.hr_admin, "offers"))[0];
    assert.equal(offer.files.length, 2);
    assert.equal((await w.e.query(w.a.employee, "offers")).length, 0);
    await assert.rejects(
      w.e.propose(w.a.hr_admin, "offer.send", {
        id: offer.id,
        version: offer.version,
      }),
    );
    await apply(w, w.a.hr_admin, "offer.send", {
      id: offer.id,
      version: offer.version,
      legal_review_confirmed: true,
    });
    offer = (await w.e.query(w.a.employee, "offers"))[0];
    const b = await blob(w, w.a.employee);
    await apply(w, w.a.employee, "offer.signed", {
      id: offer.id,
      version: offer.version,
      blob_id: b,
    });
    offer = (await w.e.query(w.a.hr_admin, "offers"))[0];
    await apply(w, w.a.hr_admin, "offer.verify", {
      id: offer.id,
      version: offer.version,
    });
    assert.equal(
      (await w.e.read(w.a.hr_admin, "employees", row.id)).employment_status,
      "inactive",
    );
  } finally {
    await w.s.close();
  }
});
test("requests update only after review and workflows use configuration owners", async () => {
  const w = await world();
  try {
    let row = await employee(w);
    await apply(w, w.a.employee, "request.create", {
      employee_id: row.id,
      version: row.version,
      message: "Correct phone",
      changes: { phone: "555" },
    });
    const request = (await w.e.query(w.a.employee, "requests"))[0];
    assert.notEqual(
      (await w.e.read(w.a.employee, "employees", row.id)).phone,
      "555",
    );
    await apply(w, w.a.hr_admin, "request.approve", {
      id: request.id,
      version: request.version,
      note: "Checked",
    });
    row = await w.e.read(w.a.hr_admin, "employees", row.id);
    assert.equal(row.phone, "555");
    w.a.employee = await w.s.one(
      "SELECT * FROM users WHERE id=?",
      w.a.employee.id,
    );
    await apply(w, w.a.hr_admin, "workflow.start", {
      id: row.id,
      version: row.version,
      definition: "onboarding",
    });
    const wf = (await w.e.query(w.a.employee, "workflows"))[0];
    await assert.rejects(
      w.e.propose(w.a.hr_admin, "workflow.advance", {
        id: wf.id,
        version: wf.version,
      }),
    );
    await apply(w, w.a.employee, "workflow.advance", {
      id: wf.id,
      version: wf.version,
    });
    assert.equal(
      (await w.e.query(w.a.hr_admin, "workflows"))[0].state,
      "review",
    );
  } finally {
    await w.s.close();
  }
});
test("delivery uses identifier jobs, and uncertain sends are never retried automatically", async () => {
  const w = await world();
  try {
    await apply(w, w.a.hr_admin, "employee.create", {
      values: { name: "Invitee", email: "invitee@test.example", phone: "123" },
    });
    const job = (await w.s.all("SELECT * FROM jobs"))[0];
    assert(!job.payload.includes("password"));
    let sent;
    await runJob(w.s, async (message) => {
      sent = message;
      throw Error("timeout");
    });
    assert(sent.text.includes("Temporary password:"));
    assert.equal(
      (await w.s.one("SELECT status FROM jobs")).status,
      "delivery_unknown",
    );
    assert.equal(
      await runJob(w.s, async () => {
        throw Error("must not repeat");
      }),
      null,
    );
  } finally {
    await w.s.close();
  }
});
test("HTTP authentication, internal capability isolation and CSRF are enforced", async () => {
  process.env.BOOTSTRAP_EMAIL = "admin@http.example";
  process.env.BOOTSTRAP_PASSWORD = PASSWORD;
  process.env.SERVICE_SECRET = "x".repeat(40);
  process.env.APP_URL = "http://test.example";
  const store = await new Store().open(":memory:");
  const { server } = await createServer({ store, background: false });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const base = "http://127.0.0.1:" + server.address().port;
  try {
    const login = await fetch(base + "/api/auth/login", {
      method: "POST",
      headers: {
        Origin: "http://test.example",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ email: "admin@http.example", password: PASSWORD }),
    });
    assert.equal(login.status, 200);
    const cookie = login.headers.get("set-cookie").split(";")[0],
      s = await login.json();
    assert.equal(
      (
        await fetch(base + "/api/proposals", {
          method: "POST",
          headers: {
            Origin: "http://test.example",
            Cookie: cookie,
            "Content-Type": "application/json",
          },
          body: "{}",
        })
      ).status,
      403,
    );
    assert.equal(
      (
        await fetch(base + "/internal/schema", {
          headers: { Authorization: "Bearer " + "x".repeat(40) },
        })
      ).status,
      403,
    );
    const schema = await fetch(base + "/api/schema", {
      headers: { Cookie: cookie },
    });
    assert.equal(schema.status, 200);
    assert(
      (await schema.json()).operations.some((o) => o.id === "company.setup"),
    );
  } finally {
    await new Promise((r) => server.close(r));
    await store.close();
  }
});

test("a new collection and operation run from configuration without pipeline or route changes", async () => {
  const w = await world();
  blueprint.entities.receipts = {
    label: "Receipts",
    read: { hr_admin: "tenant" },
    schema: {
      type: "object",
      properties: { vendor: { type: "string" }, amount: { type: "number" } },
      required: ["vendor", "amount"],
      additionalProperties: false,
    },
  };
  blueprint.operations["receipt.create"] = {
    label: "Create receipt",
    roles: ["hr_admin"],
    schema: {
      type: "object",
      properties: { vendor: { type: "string" }, amount: { type: "number" } },
      required: ["vendor", "amount"],
      additionalProperties: false,
    },
    checks: [],
    steps: [
      {
        command: "record.create",
        entity: "receipts",
        values: {
          vendor: { $: "input.vendor" },
          amount: { $: "input.amount" },
        },
      },
    ],
  };
  try {
    await apply(w, w.a.hr_admin, "receipt.create", {
      vendor: "Synthetic supplier",
      amount: 500,
    });
    assert.equal((await w.e.query(w.a.hr_admin, "receipts"))[0].amount, 500);
  } finally {
    delete blueprint.entities.receipts;
    delete blueprint.operations["receipt.create"];
    await w.s.close();
  }
});
test("semantic index excludes contacts and rejects forged or stale hits", async () => {
  const w = await world();
  const before = { ...process.env };
  try {
    const row = await employee(w);
    const { drainIndex, semanticSearch } = await import("../src/memory.js");
    Object.assign(process.env, {
      QDRANT_URL: "https://qdrant.test",
      EMBEDDING_BASE_URL: "https://embed.test/v1",
      EMBEDDING_MODEL: "synthetic",
      EMBEDDING_API_KEY: "synthetic",
    });
    const sent = [];
    const fake = async (url, opts = {}) => {
      sent.push({ url, body: opts.body });
      if (url.includes("/embeddings"))
        return new Response(
          JSON.stringify({ data: [{ embedding: [1, 0, 0] }] }),
          { status: 200 },
        );
      if (url.endsWith("/points/query"))
        return new Response(
          JSON.stringify({
            result: {
              points: [
                {
                  payload: {
                    tenant: w.tenant,
                    entity: "employees",
                    id: row.id,
                    owner: row.owner,
                    version: row.version,
                  },
                  score: 1,
                },
                {
                  payload: {
                    tenant: "foreign",
                    entity: "employees",
                    id: row.id,
                    version: row.version,
                  },
                  score: 1,
                },
                {
                  payload: {
                    tenant: w.tenant,
                    entity: "employees",
                    id: row.id,
                    version: 999,
                  },
                  score: 1,
                },
              ],
            },
          }),
          { status: 200 },
        );
      return new Response("{}", { status: 200 });
    };
    assert.equal(await drainIndex(w.s, fake), 1);
    const embeddings = sent.filter((x) => x.url.includes("/embeddings"));
    assert(!embeddings[0].body.includes("employee@test.example"));
    assert(!embeddings[0].body.includes("9999999999"));
    const found = await semanticSearch(w.e, w.a.employee, "test", fake);
    assert.equal(found.length, 1);
    const q = JSON.parse(
      sent.find((x) => x.url.endsWith("/points/query")).body,
    );
    assert.equal(q.filter.must[0].match.value, w.tenant);
  } finally {
    for (const k of Object.keys(process.env))
      if (!Object.hasOwn(before, k)) delete process.env[k];
    Object.assign(process.env, before);
    await w.s.close();
  }
});
test("real infrastructure OCR reads a synthetic PDF without a Python extraction module", async () => {
  const { render } = await import("../src/connectors.js");
  const files = await render(
    "INCOME TAX DEPARTMENT\nPERMANENT ACCOUNT NUMBER\nABCDE1234F\nName\nTEST PERSON",
    { record: {}, config: { company: {} }, template: "synthetic" },
  );
  const text = await ocr(files[0].bytes, "application/pdf");
  assert.match(text.replace(/\s/g, ""), /ABCDE1234F/);
});

test("invitation links require a claim CSRF token and activate once", async () => {
  const w = await world();
  const old = process.env.INVITE_MODE;
  process.env.INVITE_MODE = "link";
  process.env.APP_URL = "http://test.example";
  let server;
  try {
    await apply(w, w.a.hr_admin, "employee.create", {
      values: { name: "Link User", email: "link@test.example", phone: "123" },
    });
    let message;
    await runJob(w.s, async (m) => {
      message = m;
    });
    const token = message.text.split("?invite=")[1];
    assert(token);
    const built = await createServer({ store: w.s, background: false });
    server = built.server;
    await new Promise((r) => server.listen(0, "127.0.0.1", r));
    const base = "http://127.0.0.1:" + server.address().port,
      headers = {
        Origin: "http://test.example",
        "Content-Type": "application/json",
      };
    const exchange = await fetch(base + "/api/invite/exchange", {
      method: "POST",
      headers,
      body: JSON.stringify({ token }),
    });
    assert.equal(exchange.status, 200);
    const claim = await exchange.json(),
      cookie = exchange.headers.get("set-cookie").split(";")[0];
    assert.equal(
      (
        await fetch(base + "/api/invite/activate", {
          method: "POST",
          headers: { ...headers, Cookie: cookie },
          body: JSON.stringify({ password: PASSWORD }),
        })
      ).status,
      403,
    );
    const activated = await fetch(base + "/api/invite/activate", {
      method: "POST",
      headers: { ...headers, Cookie: cookie, "X-CSRF-Token": claim.csrf },
      body: JSON.stringify({ password: PASSWORD }),
    });
    assert.equal(activated.status, 200);
    assert.equal((await activated.json()).user.must_change, false);
    assert.equal(
      (
        await fetch(base + "/api/invite/exchange", {
          method: "POST",
          headers,
          body: JSON.stringify({ token }),
        })
      ).status,
      403,
    );
  } finally {
    if (server) await new Promise((r) => server.close(r));
    if (old === undefined) delete process.env.INVITE_MODE;
    else process.env.INVITE_MODE = old;
    await w.s.close();
  }
});
test(
  "the same generic engine commits and rolls back on PostgreSQL",
  { skip: !process.env.PG_TEST_URL },
  async () => {
    const w = await world(process.env.PG_TEST_URL);
    try {
      const row = await employee(w);
      assert.equal(
        (await w.e.read(w.a.hr_admin, "employees", row.id)).name,
        "Test Person",
      );
      const before = (await w.e.config(w.a.hr_admin)).revision;
      await assert.rejects(
        w.s.batch([
          {
            sql: "UPDATE tenants SET revision=revision+1 WHERE id=?",
            params: [w.tenant],
          },
          {
            sql: "SELECT id FROM tenants WHERE id=?",
            params: ["missing"],
            expect: 1,
          },
        ]),
      );
      assert.equal((await w.e.config(w.a.hr_admin)).revision, before);
    } finally {
      await w.s.close();
    }
  },
);
test("structured Markdown configuration publishes through the generic command interpreter", async () => {
  const w = await world();
  try {
    const current = await w.e.config(w.a.owner),
      next = structuredClone(current.config);
    next.company.name = "Configured through a document";
    await apply(w, w.a.owner, "configuration.publish_document", {
      document:
        "# Company settings\n```json\n" + JSON.stringify(next) + "\n```",
      expected_revision: current.revision,
    });
    assert.equal(
      (await w.e.config(w.a.owner)).config.company.name,
      "Configured through a document",
    );
  } finally {
    await w.s.close();
  }
});
test("uncertain delivery requires explicit mailbox review before manual retry", async () => {
  const w = await world();
  try {
    await apply(w, w.a.hr_admin, "employee.create", {
      values: {
        name: "Invitee",
        email: "uncertain@test.example",
        phone: "123",
      },
    });
    await runJob(w.s, async () => {
      throw Error("Network timeout");
    });
    const job = await w.s.one(
      "SELECT * FROM jobs WHERE status='delivery_unknown'",
    );
    await assert.rejects(
      w.e.propose(w.a.hr_admin, "delivery.resolve", {
        id: job.id,
        expected_status: "delivery_unknown",
        resolution: "pending",
        mailbox_checked: false,
      }),
    );
    await apply(w, w.a.hr_admin, "delivery.resolve", {
      id: job.id,
      expected_status: "delivery_unknown",
      resolution: "cancelled",
      mailbox_checked: true,
    });
    assert.equal(
      (await w.s.one("SELECT * FROM jobs WHERE id=?", job.id)).status,
      "cancelled",
    );
  } finally {
    await w.s.close();
  }
});
test("archive restores to draft with revoked sessions and renewed verification", async () => {
  const w = await world();
  try {
    const row = await employee(w);
    await apply(w, w.a.hr_admin, "employee.archive", {
      id: row.id,
      version: row.version,
    });
    await assert.rejects(w.e.read(w.a.hr_admin, "employees", row.id));
    const archived = (
      await w.e.query(w.a.hr_admin, "employees", {}, 20, true)
    )[0];
    assert.equal(
      (await w.s.one("SELECT disabled FROM users WHERE id=?", row.owner))
        .disabled,
      1,
    );
    await apply(w, w.a.hr_admin, "employee.restore", {
      id: row.id,
      version: archived.version,
    });
    const restored = await w.e.read(w.a.hr_admin, "employees", row.id);
    assert.equal(restored.status, "draft");
    assert.equal(restored.status_reason, "pending_verification");
    assert.equal(restored.employment_status, "inactive");
    assert.equal(
      (await w.s.one("SELECT disabled FROM users WHERE id=?", row.owner))
        .disabled,
      0,
    );
  } finally {
    await w.s.close();
  }
});
test("the agent can compose dependent operations into one atomic reviewed plan", async () => {
  const w = await world();
  try {
    const config = structuredClone(defaults);
    config.company.address = "Synthetic address";
    config.company.signatory = "Synthetic signatory";
    await apply(w, w.a.owner, "configuration.publish", {
      config,
      expected_revision: (await w.e.config(w.a.owner)).revision,
    });
    const terms = {
      designation: "Engineer",
      department: "IT",
      work_location: "Test",
      reporting_manager: "Manager",
      joining_date: "2027-01-01",
      valid_until: "2099-01-01",
      employment_type: "full_time",
      currency: "INR",
      compensation: [{ label: "Base", annual_amount: 1000 }],
      notice_period: "30 days",
    };
    const steps = [
      {
        operation: "employee.create",
        input: {
          values: {
            name: "Planned Employee",
            email: "planned@test.example",
            phone: "123",
          },
        },
      },
      {
        operation: "offer.generate",
        input: {
          employee_id: { from_step: 0, field: "id" },
          employee_version: { from_step: 0, field: "version" },
          terms,
        },
      },
    ];
    const p = await tool(w.e, w.a.hr_admin, "propose_plan", { steps });
    assert.equal((await w.e.query(w.a.hr_admin, "employees")).length, 0);
    await w.e.confirm(w.a.hr_admin, p.proposal);
    assert.equal((await w.e.query(w.a.hr_admin, "employees")).length, 1);
    assert.equal((await w.e.query(w.a.hr_admin, "offers")).length, 1);
    await assert.rejects(
      tool(w.e, w.a.employee, "propose_plan", {
        steps: [
          {
            operation: "invite.owner",
            input: { name: "Forbidden", email: "forbidden@test.example" },
          },
        ],
      }),
    );
  } finally {
    await w.s.close();
  }
});
test("owner can invite an approver and a separate approver can approve submitted onboarding", async () => {
  const w = await world();
  try {
    await apply(w, w.a.owner, "invite.hr_approver", {
      name: "Independent Approver",
      email: "approver@test.example",
    });
    let approver = await w.s.one(
      "SELECT * FROM users WHERE email=?",
      "approver@test.example",
    );
    assert.equal(approver.role, "hr_approver");
    await w.s.run("UPDATE users SET must_change=0 WHERE id=?", approver.id);
    approver = await w.s.one("SELECT * FROM users WHERE id=?", approver.id);
    let row = await employee(w);
    for (const kind of ["PAN_CARD", "AADHAAR_CARD", "CHEQUE"])
      row = await attach(w, row, kind);
    await apply(w, w.a.employee, "onboarding.submit", {
      id: row.id,
      version: row.version,
    });
    row = await w.e.read(approver, "employees", row.id);
    await w.s.run(
      "UPDATE users SET role=? WHERE id=?",
      "hr_approver",
      w.a.employee.id,
    );
    const maker = await w.s.one(
      "SELECT * FROM users WHERE id=?",
      w.a.employee.id,
    );
    await assert.rejects(
      w.e.propose(maker, "onboarding.onboard", {
        id: row.id,
        version: row.version,
      }),
    );
    await apply(w, approver, "onboarding.onboard", {
      id: row.id,
      version: row.version,
    });
    assert.equal(
      (await w.e.read(approver, "employees", row.id)).status,
      "onboarded",
    );
  } finally {
    await w.s.close();
  }
});

test("owner capacity is per-company configuration, supports more than two and unlimited, and invalidates pending invitations", async () => {
  const w = await world();
  try {
    const initial = await w.e.config(w.a.owner);
    assert.equal(initial.config.access.role_limits.owner, null);
    for (let i = 0; i < 4; i++)
      await apply(w, w.a.super_admin, "invite.owner", {
        name: "Co-owner " + i,
        email: `coowner${i}@test.example`,
      });
    assert.equal(
      Number(
        (
          await w.s.one(
            "SELECT count(*) n FROM users WHERE tenant=? AND role='owner'",
            w.tenant,
          )
        ).n,
      ),
      5,
    );
    const pending = await w.e.propose(w.a.super_admin, "invite.owner", {
      name: "Pending",
      email: "pending@test.example",
    });
    const current = await w.e.config(w.a.owner),
      config = structuredClone(current.config);
    config.access.role_limits.owner = 5;
    await apply(w, w.a.owner, "configuration.publish", {
      config,
      expected_revision: current.revision,
    });
    await assert.rejects(w.e.confirm(w.a.super_admin, pending.proposal));
    await assert.rejects(
      w.e.propose(w.a.super_admin, "invite.owner", {
        name: "Sixth",
        email: "sixth@test.example",
      }),
      /capacity/,
    );
    const next = await w.e.config(w.a.owner);
    next.config.access.role_limits.owner = 6;
    await apply(w, w.a.owner, "configuration.publish", {
      config: next.config,
      expected_revision: next.revision,
    });
    await apply(w, w.a.super_admin, "invite.owner", {
      name: "Sixth",
      email: "sixth@test.example",
    });
    assert.equal(
      Number(
        (
          await w.s.one(
            "SELECT count(*) n FROM users WHERE tenant=? AND role='owner'",
            w.tenant,
          )
        ).n,
      ),
      6,
    );
    // A pre-existing company with no access section inherits configured defaults without rewriting its database.
    const legacy = structuredClone(defaults);
    delete legacy.access;
    await w.s.run(
      "UPDATE tenants SET config=? WHERE id=?",
      JSON.stringify(legacy),
      w.tenant,
    );
    assert.equal(
      (await w.e.config(w.a.owner)).config.access.role_limits.owner,
      null,
    );
    for (const invalid of [0, -1, 1.5, "unlimited", false]) {
      const c = structuredClone(defaults);
      c.access.role_limits.owner = invalid;
      assert.throws(() => validateConfig(c));
    }
    assert.equal(
      (await w.e.catalog(w.a.owner)).configuration.access.role_limits.owner,
      null,
    );
    assert.equal((await w.e.catalog(w.a.employee)).configuration, undefined);
  } finally {
    await w.s.close();
  }
});
test("HR can approve another person they prepared; maker separation is optional and self-approval remains forbidden", async () => {
  const w = await world();
  try {
    let row = await employee(w);
    for (const kind of ["PAN_CARD", "AADHAAR_CARD", "CHEQUE"])
      row = await attach(w, row, kind);
    await apply(w, w.a.employee, "onboarding.submit", {
      id: row.id,
      version: row.version,
    });
    row = await w.e.read(w.a.hr_admin, "employees", row.id);
    const native = await w.s.one("SELECT data FROM records WHERE id=?", row.id),
      data = JSON.parse(native.data);
    data.last_maker = w.a.hr_admin.id;
    await w.s.run(
      "UPDATE records SET data=? WHERE id=?",
      JSON.stringify(data),
      row.id,
    );
    const current = await w.e.config(w.a.owner);
    current.config.access.require_different_maker = true;
    await apply(w, w.a.owner, "configuration.publish", {
      config: current.config,
      expected_revision: current.revision,
    });
    await assert.rejects(
      w.e.propose(w.a.hr_admin, "onboarding.onboard", {
        id: row.id,
        version: row.version,
      }),
      /different person/,
    );
    const next = await w.e.config(w.a.owner);
    next.config.access.require_different_maker = false;
    await apply(w, w.a.owner, "configuration.publish", {
      config: next.config,
      expected_revision: next.revision,
    });
    await w.s.run(
      "UPDATE users SET role=? WHERE id=?",
      "hr_admin",
      w.a.employee.id,
    );
    const self = await w.s.one(
      "SELECT * FROM users WHERE id=?",
      w.a.employee.id,
    );
    await assert.rejects(
      w.e.propose(self, "onboarding.onboard", {
        id: row.id,
        version: row.version,
      }),
      /different person/,
    );
    await apply(w, w.a.hr_admin, "onboarding.onboard", {
      id: row.id,
      version: row.version,
    });
    assert.equal(
      (await w.e.read(w.a.hr_admin, "employees", row.id)).status,
      "onboarded",
    );
  } finally {
    await w.s.close();
  }
});
test("HR checker is restricted to reviewing onboarding rather than creating accounts or editing employee details", async () => {
  const w = await world();
  try {
    await apply(w, w.a.owner, "invite.hr_approver", {
      name: "Checker",
      email: "checker@test.example",
    });
    const checker = await w.s.one(
      "SELECT * FROM users WHERE email=?",
      "checker@test.example",
    );
    const ops = (await w.e.catalog(checker)).operations.map((x) => x.id);
    assert.ok(ops.includes("onboarding.onboard"));
    assert.ok(ops.includes("onboarding.reopen"));
    assert.ok(ops.includes("document.name_review"));
    for (const op of [
      "employee.create",
      "employee.update",
      "account.update",
      "invite.employee",
      "document.correct",
      "configuration.publish",
      "onboarding.offboard",
    ])
      assert.ok(!ops.includes(op), op);
    await assert.rejects(
      w.e.propose(checker, "employee.create", {
        values: { name: "Denied", email: "denied@test.example", phone: "123" },
      }),
      /not permitted/,
    );
  } finally {
    await w.s.close();
  }
});

test("approver roster reads configured account groups even when employee and workflow collections are empty", async () => {
  const w = await world();
  try {
    assert.equal((await w.e.query(w.a.owner, "employees")).length, 0);
    const result = await tool(w.e, w.a.owner, "list_accounts", {
      group: "hr_approvers",
    });
    assert.deepEqual(result.accounts.map((u) => u.role).sort(), [
      "hr_admin",
      "operation",
    ]);
    assert.equal(result.count, 2);
    assert.equal(result.ui.title, "HR approvers");
    assert.ok(
      result.accounts.every((u) => !("password" in u) && !("tenant" in u)),
    );
    const other = id();
    await w.s.run(
      "INSERT INTO tenants VALUES(?,?,?,1)",
      other,
      "Other company",
      JSON.stringify(defaults),
    );
    await w.s.run(
      "INSERT INTO users(id,tenant,name,email,role,password,must_change) VALUES(?,?,?,?,?,?,0)",
      id(),
      other,
      "Hidden",
      "hidden@test.example",
      "hr_approver",
      "unused",
    );
    await w.s.run("UPDATE users SET disabled=1 WHERE id=?", w.a.operation.id);
    assert.equal(
      (await tool(w.e, w.a.owner, "list_accounts", { group: "hr_approvers" }))
        .count,
      1,
    );
    assert.equal(
      (
        await tool(w.e, w.a.owner, "list_accounts", {
          group: "hr_approvers",
          include_disabled: true,
        })
      ).count,
      2,
    );
    const empty = await tool(w.e, w.a.owner, "list_accounts", {
      roles: ["hr_approver"],
    });
    assert.equal(empty.count, 0);
    assert.equal(empty.empty_message, "The list is empty.");
    assert.equal(
      (
        await tool(w.e, w.a.employee, "list_accounts", {
          group: "hr_approvers",
        })
      ).count,
      0,
    );
    assert.equal(
      (await w.e.catalog(w.a.owner)).account_groups.hr_approvers.roles.includes(
        "hr_admin",
      ),
      true,
    );
  } finally {
    await w.s.close();
  }
});
