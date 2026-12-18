// Import existing conversation history into the platform.
// Import a mongoexport --jsonArray dump for accounts already present in the existing database. Never revives pending plans.
import { readFile } from "node:fs/promises";
import { Store, id } from "../platform/src/store.js";
const source = process.argv[2],
  target = process.env.DATABASE_URL || process.argv[3];
if (!source || !target)
  throw Error(
    "Pass an exported conversation JSON file and destination database.",
  );
const documents = JSON.parse(await readFile(source, "utf8"));
if (!Array.isArray(documents))
  throw Error("Export with mongoexport --jsonArray.");
const store = await new Store().open(target);
try {
  const statements = [],
    threads = new Map();
  let messages = 0;
  for (const document of documents) {
    const user = await store.one(
      "SELECT * FROM users WHERE id=?",
      String(document.user_id),
    );
    if (!user)
      throw Error(
        "Conversation owner is missing; use the database containing the original accounts.",
      );
    const key = "legacy-thread-" + String(document.thread_id || document._id);
    if (!threads.has(key)) {
      if (await store.one("SELECT id FROM threads WHERE id=?", key))
        throw Error("Conversation was already imported.");
      threads.set(key, {
        user,
        title: document.title || "Imported conversation",
      });
    }
    const offset = Number(document.offset) || 0;
    for (const [index, m] of (document.messages || []).entries()) {
      if (!["user", "assistant"].includes(m.role)) continue;
      statements.push({
        sql: "INSERT INTO messages VALUES(?,?,?,?,?,?,?,?)",
        params: [
          id(),
          key,
          user.tenant,
          user.id,
          m.role,
          String(m.text || m.content || ""),
          "[]",
          Date.now() + offset + index,
        ],
      });
      messages++;
    }
    statements.push({
      sql: "INSERT INTO legacy_archive VALUES(?,?,?)",
      params: [id(), "mongo_conversation", JSON.stringify(document)],
    });
  }
  for (const [key, t] of threads)
    statements.unshift({
      sql: "INSERT INTO threads(id,tenant,actor,title) VALUES(?,?,?,?)",
      params: [key, t.user.tenant, t.user.id, t.title],
    });
  await store.batch(statements);
  console.log({ threads: threads.size, messages, pendingPlansReplayed: 0 });
} finally {
  await store.close();
}
