// Acquire the thread lease, issue a scoped capability and persist the response.
import { selectProvider, turnTimeoutSeconds } from "./model-providers.js";
import { workflowHistory } from "./workflow-history.js";
import * as auth from "./auth.js";
import { fail, id } from "./store.js";
export async function runTurn({
  req,
  a,
  engine,
  store,
  history,
  agentFetch,
  p,
  body,
  send,
  serviceSecret,
}) {
  await history.ensureWritable(a, decodeURIComponent(p.split("/")[3]));
  await auth.throttle(store, "chat:" + a.id, 30);
  const b = await body(req, 20000);
  if (typeof b.text !== "string" || !b.text.trim() || b.text.length > 6000)
    fail(422, "Use a message of 1–6000 characters.");
  const provider = selectProvider(b.provider);
  const agentTimeoutMs = (turnTimeoutSeconds(provider) + 10) * 1000;
  const leaseMs = agentTimeoutMs + 20000;
  const key = decodeURIComponent(p.split("/")[3]),
    thread = await store.one(
      "SELECT * FROM threads WHERE id=? AND tenant=? AND actor=?",
      key,
      a.tenant,
      a.id,
    );
  if (!thread) fail(404, "Conversation unavailable.");
  // Versioned lease: simultaneous turns cannot overwrite each other's conversation.
  await store.batch([
    {
      sql: "UPDATE threads SET version=version+1,lease=? WHERE id=? AND version=? AND lease<?",
      params: [Date.now() + leaseMs, key, thread.version, Date.now()],
      expect: 1,
    },
  ]);
  const capability = auth.secret();
  await store.run(
    "INSERT INTO runs VALUES(?,?,?)",
    auth.hash(capability),
    a.session_hash,
    Date.now() + leaseMs,
  );
  let answer;
  try {
    const catalog = await engine.catalog(a);
    const chatHistory = await workflowHistory(
      store,
      a,
      (await history.page(a, key)).messages,
    );
    const response = await agentFetch(
      (process.env.AGENT_URL || "http://127.0.0.1:8001") + "/run",
      {
        method: "POST",
        headers: {
          Authorization: "Bearer " + serviceSecret(),
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          capability,
          ...(provider ? { provider } : {}),
          request: b.text,
          context: {
            user: auth.publicUser(a),
            role: a.role,
            uploads: await store.all(
              "SELECT id,filename,mime FROM blobs WHERE tenant=? AND actor=? ORDER BY created DESC LIMIT 5",
              a.tenant,
              a.id,
            ),
            company: catalog.company,
            collections: catalog.entities,
            pending: await store.all(
              "SELECT id,operation FROM proposals WHERE actor=? AND tenant=? AND used=0 AND expires>?",
              a.id,
              a.tenant,
              Date.now(),
            ),
          },
          history: chatHistory,
        }),
        signal: AbortSignal.timeout(agentTimeoutMs),
      },
    );
    if (!response.ok) fail(502, "Agent service unavailable.");
    answer = await response.json();
  } catch {
    answer = {
      answer: "The agent is unavailable. You can still use workspace tools.",
      cards: [],
    };
  } finally {
    await store.run("DELETE FROM runs WHERE hash=?", auth.hash(capability));
  }
  const now = Date.now();
  await store.batch([
    {
      sql: "INSERT INTO messages VALUES(?,?,?,?,?,?,?,?)",
      params: [id(), key, a.tenant, a.id, "user", b.text, "[]", now],
    },
    {
      sql: "INSERT INTO messages VALUES(?,?,?,?,?,?,?,?)",
      params: [
        id(),
        key,
        a.tenant,
        a.id,
        "assistant",
        answer.answer,
        JSON.stringify(answer.cards || []),
        now + 1,
      ],
    },
    {
      sql: "UPDATE threads SET title=?,lease=0 WHERE id=?",
      params: [
        thread.title === "New conversation"
          ? b.text.slice(0, 60)
          : thread.title,
        key,
      ],
    },
  ]);
  return send(answer);
}
