// Regression tests for history — Check conversation ownership, pagination and history sources.
import test from "node:test";
import assert from "node:assert/strict";
import { Store } from "../src/store.js";
import { ConversationHistory } from "../src/conversation-history.js";
import { DatabaseSync } from "node:sqlite";
import { readFileSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
const actor = { id: "a", tenant: "tenant", role: "owner" };
const matches = (row, q) =>
  Object.entries(q).every(([k, v]) =>
    v && typeof v === "object" && "$lt" in v ? row[k] < v.$lt : row[k] === v,
  );
function mongoFixture() {
  const thread = {
    _id: "old",
    user_id: "a",
    agent: "onboarding",
    namespace: "private_agent_v2",
    title: "Earlier chat",
    updated_at: "2026-12-15T00:00:00Z",
    offset: 60,
    messages: Array.from({ length: 70 }, (_, i) => ({
      role: i % 2 ? "assistant" : "user",
      text: "message " + (i + 60),
      ...(i === 0
        ? { data: { type: "action_proposal", token: "never-replay" } }
        : {}),
    })),
  };
  const pages = [
    {
      thread_id: "old",
      user_id: "a",
      offset: 0,
      messages: Array.from({ length: 60 }, (_, i) => ({
        role: i % 2 ? "assistant" : "user",
        text: "message " + i,
      })),
    },
  ];
  const data = {
    agent_private_threads_v2: [thread],
    agent_private_threads_v2_pages: pages,
  };
  return {
    thread,
    db: {
      collection(name) {
        return {
          find(q) {
            return {
              sort() {
                return this;
              },
              async toArray() {
                return (data[name] || []).filter((r) => matches(r, q));
              },
            };
          },
          async findOne(q) {
            return (
              (data[name] || [])
                .filter((r) => matches(r, q))
                .sort((a, b) => (b.offset || 0) - (a.offset || 0))[0] || null
            );
          },
        };
      },
    },
  };
}
test("all Mongo live/archive messages can be read and continued without migrating or replaying state", async (t) => {
  const s = await new Store().open(":memory:");
  t.after(() => s.close());
  const { db, thread } = mongoFixture(),
    h = new ConversationHistory(s, { mongo: db });
  const listing = await h.list(actor);
  assert.equal(listing.conversations[0].id, "mongo:old");
  let page = await h.page(actor, "mongo:old"),
    all = [...page.messages];
  while (page.has_more) {
    page = await h.page(actor, "mongo:old", page.next_cursor);
    all = [...page.messages, ...all];
  }
  assert.equal(all.length, 130);
  assert.equal(new Set(all.map((m) => m.id)).size, 130);
  assert.equal(all[0].content, "message 0");
  assert.equal(all.at(-1).content, "message 129");
  const oldProposal = all.find((m) => m.content === "message 60");
  assert.equal(oldProposal.cards[0].kind, "historical");
  assert(!JSON.stringify(oldProposal).includes("never-replay"));
  assert.equal((await s.all("SELECT * FROM threads")).length, 0);
  await h.ensureWritable(actor, "mongo:old");
  assert.equal((await s.all("SELECT * FROM messages")).length, 0);
  await s.run(
    "INSERT INTO messages VALUES(?,?,?,?,?,?,?,?)",
    "new",
    "mongo:old",
    "tenant",
    "a",
    "user",
    "new message",
    "[]",
    1000,
  );
  assert.equal(
    (await h.page(actor, "mongo:old")).messages.at(-1).content,
    "new message",
  );
  assert.equal(thread.messages.length, 70);
  assert.equal((await h.list(actor)).conversations.length, 1);
});
test("history is isolated by both current tenant and historical user identity", async (t) => {
  const s = await new Store().open(":memory:");
  t.after(() => s.close());
  const h = new ConversationHistory(s, { mongo: mongoFixture().db });
  assert.equal((await h.list({ ...actor, id: "b" })).conversations.length, 0);
  await assert.rejects(
    h.page({ ...actor, id: "b" }, "mongo:old"),
    (e) => e.status === 404,
  );
  await s.run(
    "INSERT INTO threads(id,tenant,actor,title) VALUES(?,?,?,?)",
    "private",
    "other",
    "a",
    "private",
  );
  await assert.rejects(h.page(actor, "private"), (e) => e.status === 404);
});
test("current history cursor does not drop messages sharing a timestamp", async (t) => {
  const s = await new Store().open(":memory:");
  t.after(() => s.close());
  const h = new ConversationHistory(s, { uri: "" });
  await s.run(
    "INSERT INTO threads(id,tenant,actor,title) VALUES(?,?,?,?)",
    "current",
    "tenant",
    "a",
    "Current",
  );
  for (let i = 0; i < 135; i++)
    await s.run(
      "INSERT INTO messages VALUES(?,?,?,?,?,?,?,?)",
      String(i).padStart(3, "0"),
      "current",
      "tenant",
      "a",
      "user",
      "message " + i,
      "[]",
      1000,
    );
  let p = await h.page(actor, "current"),
    all = [...p.messages];
  while (p.has_more) {
    p = await h.page(actor, "current", p.next_cursor);
    all = [...p.messages, ...all];
  }
  assert.equal(all.length, 135);
  assert.equal(new Set(all.map((m) => m.id)).size, 135);
});
test("native pre-Mongo SQL history remains readable in place", async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "aido-history-")),
    path = join(dir, "source.sqlite"),
    db = new DatabaseSync(path);
  db.exec(
    readFileSync(
      new URL("fixtures/existing-sqlite.sql", import.meta.url),
      "utf8",
    ),
  );
  db.prepare(
    "INSERT INTO users(id,email,name,role,password,tenant_id) VALUES(?,?,?,?,?,?)",
  ).run("a", "a@test.example", "A", "owner", "unchanged", "tenant");
  db.prepare("INSERT INTO tenants VALUES(?,?,?,?,?)").run(
    "tenant",
    "Company",
    "{}",
    1,
    1,
  );
  db.prepare(
    "INSERT INTO chat_conversations(id,user_id,updated) VALUES(?,?,?)",
  ).run("oldsql", "a", 1);
  for (let i = 0; i < 70; i++)
    db.prepare(
      "INSERT INTO chat_messages(conversation_id,user_id,role,content,created) VALUES(?,?,?,?,?)",
    ).run("oldsql", "a", "user", "old " + i, i);
  db.close();
  const s = await new Store().open(path, { layout: "existing" });
  t.after(async () => {
    await s.close();
    rmSync(dir, { recursive: true, force: true });
  });
  const h = new ConversationHistory(s, { uri: "" });
  assert.equal((await h.list(actor)).conversations[0].id, "sql:oldsql");
  const first = await h.page(actor, "sql:oldsql"),
    older = await h.page(actor, "sql:oldsql", first.next_cursor);
  assert.equal(first.messages.length + older.messages.length, 70);
  assert.equal((await s.rawOne("SELECT count(*) n FROM chat_messages")).n, 70);
});
test("Mongo outages are reported without hiding SQL conversations or exposing connection strings", async (t) => {
  const s = await new Store().open(":memory:");
  t.after(() => s.close());
  await s.run(
    "INSERT INTO threads(id,tenant,actor,title) VALUES(?,?,?,?)",
    "one",
    "tenant",
    "a",
    "Saved SQL",
  );
  const h = new ConversationHistory(s, {
    mongo: {
      collection() {
        throw Error("private connection URL");
      },
    },
  });
  const result = await h.list(actor);
  assert.equal(result.conversations[0].title, "Saved SQL");
  assert(result.warnings.length);
  assert(!JSON.stringify(result).includes("private connection URL"));
});
test(
  "current history listing and timestamp pagination work on PostgreSQL",
  { skip: !process.env.PG_HISTORY_TEST_URL },
  async (t) => {
    const s = await new Store().open(process.env.PG_HISTORY_TEST_URL);
    t.after(() => s.close());
    const a = { ...actor, tenant: "pg-history-tenant" },
      h = new ConversationHistory(s, { uri: "" });
    await s.run(
      "INSERT INTO threads(id,tenant,actor,title) VALUES(?,?,?,?)",
      "pg-history",
      "pg-history-tenant",
      "a",
      "PG history",
    );
    for (let i = 0; i < 63; i++)
      await s.run(
        "INSERT INTO messages VALUES(?,?,?,?,?,?,?,?)",
        "pg-history-" + String(i).padStart(3, "0"),
        "pg-history",
        "pg-history-tenant",
        "a",
        "user",
        "message " + i,
        "[]",
        1000,
      );
    assert.equal((await h.list(a)).conversations[0].title, "PG history");
    const page = await h.page(a, "pg-history"),
      older = await h.page(a, "pg-history", page.next_cursor);
    assert.equal(page.messages.length + older.messages.length, 63);
    const home = await h.ongoing(a),
      ongoing = await h.page(a, home.id),
      earlier = await h.page(a, home.id, ongoing.next_cursor);
    assert.equal(ongoing.messages.length + earlier.messages.length, 63);
  },
);
test("original UI API opens and continues an encoded historical conversation ID", async (t) => {
  const { createServer } = await import("../src/server.js"),
    { defaults } = await import("../src/engine.js"),
    { passwordHash } = await import("../src/auth.js");
  process.env.APP_URL = "http://history.example";
  process.env.SERVICE_SECRET = "h".repeat(40);
  const s = await new Store().open(":memory:");
  await s.run(
    "INSERT INTO tenants VALUES(?,?,?,1)",
    "tenant",
    "Company",
    JSON.stringify(defaults),
  );
  await s.run(
    "INSERT INTO users(id,tenant,email,name,role,password,must_change) VALUES(?,?,?,?,?,?,0)",
    "a",
    "tenant",
    "history@test.example",
    "History Person",
    "owner",
    await passwordHash("synthetic-history-pass"),
  );
  const fixture = mongoFixture(),
    h = new ConversationHistory(s, { mongo: fixture.db });
  let captured;
  const { server } = await createServer({
    store: s,
    historySource: h,
    background: false,
    agentFetch: async (_url, options) => {
      captured = JSON.parse(options.body);
      return new Response(
        JSON.stringify({ answer: "Continued saved conversation.", cards: [] }),
      );
    },
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  t.after(async () => {
    await new Promise((resolve) => server.close(resolve));
    await s.close();
  });
  const base = "http://127.0.0.1:" + server.address().port;
  const login = await fetch(base + "/api/auth/login", {
    method: "POST",
    headers: {
      Origin: "http://history.example",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      email: "history@test.example",
      password: "synthetic-history-pass",
    }),
  });
  const session = await login.json(),
    headers = {
      Cookie: login.headers.get("set-cookie").split(";")[0],
      Origin: "http://history.example",
      "Content-Type": "application/json",
      "X-CSRF-Token": session.csrf_token,
    };
  const first = await (
    await fetch(base + "/api/conversations/mongo%3Aold", { headers })
  ).json();
  assert.equal(first.id, "mongo:old");
  assert.equal(first.messages.at(-1).text, "message 129");
  assert(first.has_more);
  const response = await fetch(base + "/api/conversations/mongo%3Aold/turn", {
    method: "POST",
    headers,
    body: JSON.stringify({ text: "continue" }),
  });
  const reply = await response.json();
  assert.equal(response.status, 200);
  assert.equal(reply.messages.at(-1).text, "Continued saved conversation.");
  assert(captured.history.some((m) => m.content === "message 129"));
  assert.equal(fixture.thread.messages.length, 70);
  assert.equal((await s.all("SELECT * FROM messages")).length, 2);
  const home = await (
    await fetch(base + "/api/conversation-home", { headers })
  ).json();
  const restored = await (
    await fetch(base + "/api/conversations/" + encodeURIComponent(home.id), {
      headers,
    })
  ).json();
  assert.equal(restored.messages.at(-1).text, "Continued saved conversation.");
  assert.equal(
    (await (await fetch(base + "/api/conversation-home", { headers })).json())
      .id,
    home.id,
  );
  assert.equal((await s.all("SELECT * FROM messages")).length, 2);
});
test("one ongoing conversation resumes original Mongo history and earlier runtime messages without copying them", async (t) => {
  const s = await new Store().open(":memory:");
  t.after(() => s.close());
  const h = new ConversationHistory(s, { mongo: mongoFixture().db });
  for (const [id, person] of [
    ["first", "a"],
    ["second", "a"],
    ["private", "b"],
  ])
    await s.run(
      "INSERT INTO threads(id,tenant,actor,title) VALUES(?,?,?,?)",
      id,
      "tenant",
      person,
      id,
    );
  for (const [id, key, person, created] of [
    ["one", "first", "a", 1000],
    ["two", "second", "a", 1001],
    ["hidden", "private", "b", 1002],
  ])
    await s.run(
      "INSERT INTO messages VALUES(?,?,?,?,?,?,?,?)",
      id,
      key,
      "tenant",
      person,
      "user",
      id,
      "[]",
      created,
    );
  const home = await h.ongoing(actor);
  assert.equal((await h.ongoing(actor)).id, home.id);
  let page = await h.page(actor, home.id),
    all = [...page.messages];
  while (page.has_more) {
    page = await h.page(actor, home.id, page.next_cursor);
    all = [...page.messages, ...all];
  }
  assert.equal(all.length, 132);
  assert.equal(all.at(-2).content, "one");
  assert.equal(all.at(-1).content, "two");
  assert(!all.some((m) => m.content === "hidden"));
  assert.equal((await s.all("SELECT * FROM messages")).length, 3);
  await assert.rejects(
    h.page({ ...actor, id: "b" }, home.id),
    (e) => e.status === 404,
  );
});
