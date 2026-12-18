// Merge current and historical private conversations with pagination.
import { fail } from "./store.js";
import { createHash } from "node:crypto";
const PAGE = 60;
const scope = (actor) => ({
  user_id: actor.id,
  agent: "onboarding",
  namespace: "private_agent_v2",
});
const historicalCards = (m) =>
  m.data
    ? [
        {
          kind: "historical",
          title:
            m.data.type === "action_proposal"
              ? "Earlier proposal"
              : "Earlier result",
          text:
            m.data.type === "action_proposal"
              ? "This old proposal is read-only. Ask for a fresh proposal before making changes."
              : "Saved result from the earlier conversation. Ask for a fresh view to see current record details.",
        },
      ]
    : [];
export class ConversationHistory {
  constructor(
    store,
    {
      mongo = null,
      uri = process.env.MONGODB_URI,
      database = process.env.MONGODB_DATABASE || "aido",
      collection = process.env.MONGODB_CONVERSATION_COLLECTION ||
        "agent_private_threads_v2",
    } = {},
  ) {
    this.store = store;
    this.mongo = mongo;
    this.uri = uri;
    this.database = database;
    this.collectionName = collection;
  }
  async databaseClient() {
    if (this.mongo) return this.mongo;
    if (!this.uri) return null;
    if (!this.connecting)
      this.connecting = (async () => {
        const { MongoClient } = await import("mongodb");
        const client = new MongoClient(this.uri, {
          serverSelectionTimeoutMS: 4000,
          connectTimeoutMS: 4000,
          socketTimeoutMS: 5000,
          maxPoolSize: 3,
        });
        this.client = client;
        try {
          await client.connect();
          return client.db(this.database);
        } catch (error) {
          await client.close().catch(() => {});
          if (this.client === client) this.client = null;
          throw error;
        }
      })().catch((error) => {
        this.connecting = null;
        throw error;
      });
    return this.connecting;
  }
  async close() {
    await this.client?.close();
  }
  nativeSql() {
    const c = this.store.legacy?.columns;
    return (
      ["user_id", "conversation_id", "role", "content", "created", "id"].every(
        (k) => c?.get("chat_messages")?.has(k),
      ) &&
      ["id", "user_id", "updated"].every((k) =>
        c?.get("chat_conversations")?.has(k),
      )
    );
  }
  async list(actor) {
    const current = await this.store.all(
      "SELECT t.id,t.title,COALESCE(MAX(m.created),0) updated FROM threads t LEFT JOIN messages m ON m.thread=t.id AND m.tenant=t.tenant AND m.actor=t.actor WHERE t.tenant=? AND t.actor=? GROUP BY t.id,t.title",
      actor.tenant,
      actor.id,
    );
    const rows = new Map(
      current.map((r) => [
        r.id,
        { ...r, updated: Number(r.updated), source: "current" },
      ]),
    );
    const warnings = [];
    if (this.nativeSql())
      for (const r of await this.store.rawAll(
        "SELECT c.id,c.updated,(SELECT content FROM chat_messages m WHERE m.user_id=c.user_id AND m.conversation_id=c.id AND m.role='user' ORDER BY m.created,m.id LIMIT 1) title FROM chat_conversations c WHERE c.user_id=?",
        actor.id,
      )) {
        const id = "sql:" + r.id;
        if (!rows.has(id))
          rows.set(id, {
            id,
            title: String(r.title || "Earlier conversation").slice(0, 76),
            updated: Number(r.updated) * 1000,
            source: "sql",
          });
      }
    try {
      const db = await this.databaseClient();
      if (db)
        for (const r of await db
          .collection(this.collectionName)
          .find(scope(actor), {
            projection: { _id: 1, title: 1, updated_at: 1 },
          })
          .sort({ updated_at: -1 })
          .toArray()) {
          const id = "mongo:" + r._id;
          if (!rows.has(id))
            rows.set(id, {
              id,
              title: r.title || "Earlier conversation",
              updated: Date.parse(r.updated_at) || 0,
              source: "mongo",
            });
        }
    } catch {
      warnings.push(
        "Earlier MongoDB conversations are temporarily unavailable. Check the existing MongoDB connection on Render.",
      );
    }
    return {
      conversations: [...rows.values()].sort(
        (a, b) => b.updated - a.updated || a.id.localeCompare(b.id),
      ),
      warnings,
    };
  }
  async original(actor, key, before = null) {
    if (key.startsWith("mongo:")) {
      let db;
      try {
        db = await this.databaseClient();
      } catch {
        fail(
          503,
          "Earlier conversations are temporarily unavailable. Check the existing MongoDB connection.",
        );
      }
      if (!db)
        fail(
          503,
          "Set the existing MONGODB_URI to read earlier conversations.",
        );
      const raw = key.slice(6);
      const r = await db
        .collection(this.collectionName)
        .findOne(
          { ...scope(actor), _id: raw },
          { projection: { title: 1, offset: 1, messages: 1 } },
        );
      if (!r) fail(404, "Conversation unavailable.");
      // Read archive windows only when older messages are requested. No saved state,
      // leases, pending commands or confirmation tokens are ever restored.
      let page = r;
      if (before !== null && before <= Number(r.offset || 0)) {
        page = await db
          .collection(this.collectionName + "_pages")
          .findOne(
            { user_id: actor.id, thread_id: raw, offset: { $lt: before } },
            { sort: { offset: -1 } },
          );
        if (!page)
          return {
            title: r.title,
            messages: [],
            has_more: false,
            next_before: null,
          };
      }
      const offset = Number(page.offset || 0);
      const all = (page.messages || [])
        .map((m, i) => ({
          id: key + ":" + (offset + i),
          role: m.role,
          content: String(m.text ?? m.content ?? ""),
          cards: historicalCards(m),
          created: 0,
          history_cursor: offset + i,
        }))
        .filter((m) => ["user", "assistant"].includes(m.role));
      const eligible =
        before === null ? all : all.filter((m) => m.history_cursor < before);
      const messages = eligible.slice(-PAGE);
      return {
        title: r.title,
        messages,
        has_more: offset > 0 || eligible.length > PAGE,
        next_before: messages[0]?.history_cursor ?? null,
      };
    }
    if (key.startsWith("sql:") && this.nativeSql()) {
      const raw = key.slice(4),
        thread = await this.store.rawOne(
          "SELECT id FROM chat_conversations WHERE id=? AND user_id=?",
          raw,
          actor.id,
        );
      if (!thread) fail(404, "Conversation unavailable.");
      const rows = await this.store.rawAll(
        "SELECT id,role,content,created FROM chat_messages WHERE conversation_id=? AND user_id=? ORDER BY created,id",
        raw,
        actor.id,
      );
      const all = rows
        .filter((m) => ["user", "assistant"].includes(m.role))
        .map((m, i) => ({
          ...m,
          id: key + ":" + m.id,
          cards: [],
          created: Number(m.created) * 1000,
          history_cursor: i,
        }));
      const eligible =
        before === null ? all : all.filter((m) => m.history_cursor < before);
      const messages = eligible.slice(-PAGE);
      return {
        title: String(
          rows.find((m) => m.role === "user")?.content ||
            "Earlier conversation",
        ).slice(0, 76),
        messages,
        has_more: eligible.length > PAGE,
        next_before: messages[0]?.history_cursor ?? null,
      };
    }
    fail(404, "Conversation unavailable.");
  }
  historical(key) {
    return key.startsWith("mongo:") || key.startsWith("sql:");
  }
  async ensureWritable(actor, key) {
    const current = await this.store.one(
      "SELECT * FROM threads WHERE id=? AND tenant=? AND actor=?",
      key,
      actor.tenant,
      actor.id,
    );
    if (current) return current;
    if (!this.historical(key)) fail(404, "Conversation unavailable.");
    const old = await this.original(actor, key);
    await this.store.run(
      "INSERT INTO threads(id,tenant,actor,title) VALUES(?,?,?,?) ON CONFLICT(id) DO NOTHING",
      key,
      actor.tenant,
      actor.id,
      old.title || "Earlier conversation",
    );
    return this.store.one(
      "SELECT * FROM threads WHERE id=? AND tenant=? AND actor=?",
      key,
      actor.tenant,
      actor.id,
    );
  }
  ongoingId(actor) {
    return (
      "ongoing:" +
      createHash("sha256")
        .update(actor.tenant + "\0" + actor.id)
        .digest("hex")
        .slice(0, 32)
    );
  }
  async ongoing(actor) {
    const id = this.ongoingId(actor);
    await this.store.run(
      "INSERT INTO threads(id,tenant,actor,title) VALUES(?,?,?,?) ON CONFLICT(id) DO NOTHING",
      id,
      actor.tenant,
      actor.id,
      "Onboarding conversation",
    );
    return { id, title: "Onboarding conversation" };
  }
  async ongoingPage(actor, key, cursor) {
    let parsed = null;
    if (cursor) {
      try {
        parsed = JSON.parse(Buffer.from(cursor, "base64url").toString());
      } catch {
        fail(422, "Invalid history cursor.");
      }
      if (
        !parsed ||
        !["current", "original"].includes(parsed.part) ||
        !Number.isSafeInteger(parsed.before) ||
        parsed.before < 0 ||
        (parsed.id !== undefined && typeof parsed.id !== "string")
      )
        fail(422, "Invalid history cursor.");
    }
    const encode = (part, before, id) =>
      Buffer.from(
        JSON.stringify({ part, before, ...(id ? { id } : {}) }),
      ).toString("base64url");
    let messages = [];
    if (parsed?.part !== "original") {
      const before = parsed?.before ?? Number.MAX_SAFE_INTEGER;
      const rows = await this.store.all(
        "SELECT m.* FROM messages m JOIN threads t ON t.id=m.thread AND t.tenant=m.tenant AND t.actor=m.actor WHERE m.tenant=? AND m.actor=? AND (m.created<? OR (m.created=? AND m.id<?)) ORDER BY m.created DESC,m.id DESC LIMIT 61",
        actor.tenant,
        actor.id,
        before,
        before,
        parsed?.id || "",
      );
      messages = rows
        .slice(0, PAGE)
        .reverse()
        .map((m) => ({
          ...m,
          cards: typeof m.cards === "string" ? JSON.parse(m.cards) : m.cards,
        }));
      if (rows.length > PAGE)
        return {
          id: key,
          title: "Onboarding conversation",
          messages,
          has_more: true,
          next_cursor: encode(
            "current",
            Number(messages[0].created),
            messages[0].id,
          ),
        };
    }
    const listing = await this.list(actor);
    const original =
      listing.conversations.find((c) => c.id.startsWith("mongo:")) ||
      (!listing.warnings.length &&
        listing.conversations.find((c) => c.id.startsWith("sql:")));
    if (original) {
      try {
        const old = await this.original(
          actor,
          original.id,
          parsed?.part === "original" ? parsed.before : null,
        );
        return {
          id: key,
          title: "Onboarding conversation",
          messages: [...old.messages, ...messages],
          has_more: old.has_more,
          next_cursor: old.has_more
            ? encode("original", old.next_before)
            : null,
          warnings: listing.warnings,
        };
      } catch (e) {
        if (!messages.length) throw e;
        listing.warnings.push(
          "Earlier source messages are temporarily unavailable. Newer messages are still shown.",
        );
      }
    }
    return {
      id: key,
      title: "Onboarding conversation",
      messages,
      has_more: !!listing.warnings.length,
      next_cursor: listing.warnings.length
        ? encode("original", Number.MAX_SAFE_INTEGER)
        : null,
      warnings: listing.warnings,
    };
  }
  async page(actor, key, cursor = null) {
    if (key === this.ongoingId(actor))
      return this.ongoingPage(actor, key, cursor);
    const local = await this.store.one(
      "SELECT * FROM threads WHERE id=? AND tenant=? AND actor=?",
      key,
      actor.tenant,
      actor.id,
    );
    if (!local && !this.historical(key)) fail(404, "Conversation unavailable.");
    let parsed = null;
    if (cursor) {
      try {
        parsed = JSON.parse(Buffer.from(cursor, "base64url").toString());
      } catch {
        fail(422, "Invalid history cursor.");
      }
      if (
        !parsed ||
        !["current", "original"].includes(parsed.part) ||
        !Number.isSafeInteger(parsed.before) ||
        parsed.before < 0 ||
        (parsed.id !== undefined && typeof parsed.id !== "string")
      )
        fail(422, "Invalid history cursor.");
    }
    const encode = (part, before, id) =>
      Buffer.from(
        JSON.stringify({ part, before, ...(id ? { id } : {}) }),
      ).toString("base64url");
    if (parsed?.part === "original") {
      const old = await this.original(actor, key, parsed.before);
      return {
        id: key,
        title: old.title,
        messages: old.messages,
        has_more: old.has_more,
        next_cursor: old.has_more ? encode("original", old.next_before) : null,
      };
    }
    const before = parsed?.before ?? Number.MAX_SAFE_INTEGER;
    const rows = local
      ? await this.store.all(
          "SELECT * FROM messages WHERE thread=? AND tenant=? AND actor=? AND (created<? OR (created=? AND id<?)) ORDER BY created DESC,id DESC LIMIT 61",
          key,
          actor.tenant,
          actor.id,
          before,
          before,
          parsed?.id || "",
        )
      : [];
    const more = rows.length > PAGE,
      messages = rows
        .slice(0, PAGE)
        .reverse()
        .map((m) => ({
          ...m,
          cards: typeof m.cards === "string" ? JSON.parse(m.cards) : m.cards,
        }));
    if (more)
      return {
        ...local,
        messages,
        has_more: true,
        next_cursor: encode(
          "current",
          Number(messages[0].created),
          messages[0].id,
        ),
      };
    if (this.historical(key)) {
      let old;
      try {
        old = await this.original(actor, key);
      } catch (error) {
        if (!local || !messages.length) throw error;
        return {
          ...local,
          messages,
          has_more: true,
          next_cursor: encode("original", Number.MAX_SAFE_INTEGER),
          warnings: [
            "Earlier source messages are temporarily unavailable. Newer messages are still shown.",
          ],
        };
      }
      return {
        id: key,
        title: local?.title || old.title,
        messages: [...old.messages, ...messages],
        has_more: old.has_more,
        next_cursor: old.has_more ? encode("original", old.next_before) : null,
      };
    }
    return { ...local, messages, has_more: false, next_cursor: null };
  }
}
