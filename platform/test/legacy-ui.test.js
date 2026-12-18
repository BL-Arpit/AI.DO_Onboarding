// Regression tests for legacy-ui — Adapt older client operations and cards to the current API.
import test from "node:test";
import assert from "node:assert/strict";
import { createServer } from "../src/server.js";
import { Store } from "../src/store.js";
import { tool } from "../src/tools.js";
import { Engine } from "../src/engine.js";
import { oldCard } from "../src/legacy-ui.js";
test("original UI session, schema, conversation and reviewed tasks use the current engine", async (t) => {
  process.env.BOOTSTRAP_EMAIL = "ui@test.example";
  process.env.BOOTSTRAP_PASSWORD = "synthetic-password-123";
  process.env.SERVICE_SECRET = "s".repeat(40);
  process.env.APP_URL = "http://test.example";
  const store = await new Store().open(":memory:");
  let captured;
  const { server } = await createServer({
    store,
    background: false,
    agentFetch: async (_url, options) => {
      captured = JSON.parse(options.body);
      return new Response(
        JSON.stringify({
          answer: `You are ${captured.context.user.name}, signed in as ${captured.context.user.role}.`,
          cards: [],
        }),
      );
    },
  });
  await store.run(
    "UPDATE users SET role='hr_admin' WHERE email=?",
    "ui@test.example",
  );
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  t.after(() => new Promise((resolve) => server.close(resolve)));
  const base = "http://127.0.0.1:" + server.address().port;
  let cookie = "",
    csrf = "";
  async function request(path, method = "GET", body) {
    const r = await fetch(base + path, {
      method,
      headers: {
        Origin: "http://test.example",
        Cookie: cookie,
        "X-CSRF-Token": csrf,
        "Content-Type": "application/json",
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (r.headers.get("set-cookie"))
      cookie = r.headers.get("set-cookie").split(";")[0];
    const data = await r.json();
    assert(r.ok, JSON.stringify(data));
    return data;
  }
  const login = await request("/api/auth/login", "POST", {
    email: "ui@test.example",
    password: "synthetic-password-123",
  });
  csrf = login.csrf_token;
  assert(csrf);
  assert.equal(login.user.tenant_id, login.user.tenant);
  const schema = await request("/api/agent/schema");
  assert(schema.actions.includes("employee.create"));
  assert(schema.fields.every((f) => f.id));
  const thread = await request("/api/conversations", "POST");
  const reply = await request(`/api/conversations/${thread.id}/turn`, "POST", {
    text: "who am i?",
  });
  assert(
    reply.messages.at(-1).text.includes("Administrator"),
    JSON.stringify(reply),
  );
  assert(!("password" in captured.context.user));
  assert.equal(captured.context.user.email, "ui@test.example");
  const proposal = await request("/api/actions/propose", "POST", {
    steps: [
      {
        action: "employee.create",
        arguments: {
          values: {
            name: "Test Person",
            email: "person@test.example",
            phone: "123",
          },
        },
      },
    ],
  });
  assert.equal(proposal.type, "action_proposal");
  assert.equal((await store.all("SELECT * FROM records")).length, 0);
  const done = await request(
    `/api/actions/${proposal.token}/confirm`,
    "POST",
    {},
  );
  assert.equal(done.status, "completed");
  const rows = await request("/api/agent/query", "POST", {
    entity: "employees",
    limit: 100,
  });
  assert.equal(rows.rows[0].name, "Test Person");
  await store.run(
    "UPDATE users SET role='owner' WHERE email=?",
    "ui@test.example",
  );
  const studio = await request("/api/config-studio");
  studio.company.address = "Synthetic Street";
  studio.company.signatory = "Synthetic Signatory";
  const preview = await request("/api/config-studio/preview", "POST", {
    company: studio.company,
    rules: [],
    company_md: studio.company_md.replace(
      "Address: ",
      "Address: Synthetic Street",
    ),
    rules_md: "",
    expected_version: studio.version,
  });
  assert.deepEqual(preview.errors, []);
  const actor = await store.one(
    "SELECT * FROM users WHERE email=?",
    "ui@test.example",
  );
  const identity = await tool(new Engine(store), actor, "get_current_user", {});
  assert.equal(identity.name, "Administrator");
  assert(!("password" in identity));
  const config = (await new Engine(store).config(actor)).config;
  config.company.address = "Synthetic Street";
  config.company.signatory = "Synthetic Signatory";
  await store.run(
    "UPDATE tenants SET config=? WHERE id=?",
    JSON.stringify(config),
    actor.tenant,
  );
  const person = rows.rows[0];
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
  const offerProposal = await request("/api/actions/propose", "POST", {
    steps: [
      {
        action: "offer.generate",
        arguments: {
          employee_id: person.id,
          employee_version: person.version,
          terms,
        },
      },
    ],
  });
  await request(`/api/actions/${offerProposal.token}/confirm`, "POST", {});
  const offers = await request("/api/agent/offers/employee/" + person.id);
  const queued = await store.all("SELECT * FROM jobs");
  const manual = await request("/api/actions/propose", "POST", {
    steps: [
      {
        action: "offer.transition",
        arguments: {
          id: offers[0].id,
          revision: offers[0].revision,
          action: "sent",
          manual: true,
          legal_review_confirmed: true,
        },
      },
    ],
  });
  await request(`/api/actions/${manual.token}/confirm`, "POST", {});
  assert.equal((await store.all("SELECT * FROM jobs")).length, queued.length);
  assert.equal(
    (await request("/api/agent/offers/employee/" + person.id))[0].delivery,
    "manual",
  );
  await store.close();
});
test("new tool proposal cards retain the original confirmation controls", () => {
  const card = oldCard({
    kind: "proposal",
    id: "opaque",
    title: "Update employee",
    changes: [{ entity: "employees", after: { name: "Person" } }],
  });
  assert.equal(card.token, "opaque");
  assert.equal(card.type, "action_proposal");
  assert.equal(card.dry_run[0].sample[0].name, "Person");
});
