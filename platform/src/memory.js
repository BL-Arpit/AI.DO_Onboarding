// Index eligible workspace content and validate semantic search hits.
// Rebuildable semantic index. Stored records and permission checks remain authoritative.
import { createHash } from "node:crypto";
import { blueprint, unpack } from "./engine.js";
export const pointId = (key) => {
  const h = createHash("sha256").update(key).digest("hex");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20, 32)}`;
};
const configured = () =>
  process.env.QDRANT_URL &&
  process.env.EMBEDDING_BASE_URL &&
  process.env.EMBEDDING_MODEL &&
  process.env.EMBEDDING_API_KEY;
const collection = () => process.env.QDRANT_COLLECTION || "aido_context";
async function request(fetcher, path, options = {}) {
  const url = process.env.QDRANT_URL.replace(/\/$/, "");
  const response = await fetcher(url + path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(process.env.QDRANT_API_KEY
        ? { "api-key": process.env.QDRANT_API_KEY }
        : {}),
      ...options.headers,
    },
    signal: AbortSignal.timeout(10000),
  });
  return response;
}
async function vector(text, fetcher) {
  const response = await fetcher(
    process.env.EMBEDDING_BASE_URL.replace(/\/$/, "") + "/embeddings",
    {
      method: "POST",
      headers: {
        Authorization: "Bearer " + process.env.EMBEDDING_API_KEY,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ model: process.env.EMBEDDING_MODEL, input: text }),
      signal: AbortSignal.timeout(10000),
    },
  );
  if (!response.ok) throw Error("Embedding provider unavailable");
  const v = (await response.json()).data?.[0]?.embedding;
  if (!Array.isArray(v) || !v.length || v.some((x) => !Number.isFinite(x)))
    throw Error("Invalid embedding");
  return v;
}
export async function drainIndex(store, fetcher = fetch) {
  if (!configured()) return 0;
  if (!/^[a-zA-Z0-9_-]{1,80}$/.test(collection()))
    throw Error("Invalid context collection");
  const jobs = await store.all(
    "SELECT * FROM context_outbox ORDER BY id LIMIT 10",
  );
  let done = 0;
  for (const job of jobs) {
    const source = await store.one(
        "SELECT * FROM records WHERE id=? AND tenant=?",
        job.id,
        job.tenant,
      ),
      row = unpack(source),
      fields = row && blueprint.entities[row.entity]?.context_fields;
    if (!row || row.archived || !fields?.length) {
      await request(
        fetcher,
        "/collections/" + collection() + "/points/delete?wait=true",
        { method: "POST", body: JSON.stringify({ points: [pointId(job.id)] }) },
      );
      await store.run(
        "DELETE FROM context_outbox WHERE id=? AND revision=?",
        job.id,
        job.revision,
      );
      continue;
    }
    const safe = Object.fromEntries(
      fields.filter((k) => row[k] !== undefined).map((k) => [k, row[k]]),
    );
    const values = await vector(JSON.stringify(safe), fetcher);
    const path = "/collections/" + collection();
    const present = await request(fetcher, path);
    if (present.status === 404) {
      const created = await request(fetcher, path, {
        method: "PUT",
        body: JSON.stringify({
          vectors: { size: values.length, distance: "Cosine" },
        }),
      });
      if (!created.ok && created.status !== 409)
        throw Error("Index setup failed");
    }
    for (const key of ["tenant", "entity", "owner"]) {
      const indexed = await request(fetcher, path + "/index", {
        method: "PUT",
        body: JSON.stringify({ field_name: key, field_schema: "keyword" }),
      });
      if (!indexed.ok && indexed.status !== 409)
        throw Error("Index metadata setup failed");
    }
    const result = await request(fetcher, path + "/points?wait=true", {
      method: "PUT",
      body: JSON.stringify({
        points: [
          {
            id: pointId(row.id),
            vector: values,
            payload: {
              id: row.id,
              tenant: row.tenant || job.tenant,
              entity: row.entity,
              owner: row.owner || "",
              version: row.version,
            },
          },
        ],
      }),
    });
    if (!result.ok) throw Error("Index update failed");
    await store.run(
      "DELETE FROM context_outbox WHERE id=? AND revision=?",
      job.id,
      job.revision,
    );
    done++;
  }
  return done;
}
export async function semanticSearch(engine, actor, text, fetcher = fetch) {
  if (!configured()) return [];
  const choices = [];
  for (const [entity, spec] of Object.entries(blueprint.entities)) {
    const scope = spec.read[actor.role];
    if (!scope || !spec.context_fields?.length) continue;
    choices.push({
      must: [
        { key: "entity", match: { value: entity } },
        ...(scope === "self"
          ? [{ key: "owner", match: { value: actor.id } }]
          : []),
      ],
    });
  }
  if (!choices.length) return [];
  const scrubbed = text
    .replace(/\S+@\S+/g, "[email]")
    .replace(/\b\d{6,}\b/g, "[number]");
  const values = await vector(scrubbed, fetcher);
  const response = await request(
    fetcher,
    "/collections/" + collection() + "/points/query",
    {
      method: "POST",
      body: JSON.stringify({
        query: values,
        filter: {
          must: [{ key: "tenant", match: { value: actor.tenant } }],
          should: choices,
        },
        with_payload: true,
        limit: 10,
      }),
    },
  );
  if (response.status === 404) return [];
  if (!response.ok) throw Error("Context search unavailable");
  const matches = [];
  for (const hit of (await response.json()).result?.points || []) {
    const p = hit.payload;
    if (p?.tenant !== actor.tenant) continue;
    try {
      const row = await engine.store.redactRecord(
        actor,
        await engine.read(actor, p.entity, p.id),
      );
      if (row.version !== p.version) continue;
      matches.push({
        entity: p.entity,
        id: row.id,
        name: row.name,
        status: row.status,
        score: hit.score,
      });
    } catch {}
  }
  return matches;
}
