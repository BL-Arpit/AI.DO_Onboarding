// Route HTTP requests and enforce session, origin and CSRF boundaries.
import { observeRequest } from "./telemetry.js";
import { restoreReviews } from "./workflow-history.js";
import { runTurn } from "./runTurn.js";
import { stageUpload } from "./stageUpload.js";
import { startLogin } from "./startLogin.js";
import http from "node:http";
import { modelProviders } from "./model-providers.js";
import { readFileSync, existsSync } from "node:fs";
import { resolve, extname } from "node:path";
import { fileURLToPath } from "node:url";
import Ajv from "ajv";

import { Store, fail, id } from "./store.js";
import { Engine, defaults, blueprint } from "./engine.js";
import * as auth from "./auth.js";
import { functions, tool } from "./tools.js";
import { runJob } from "./connectors.js";
import { drainIndex } from "./memory.js";
import { legacyUi, oldMessages } from "./legacy-ui.js";
import { ConversationHistory } from "./conversation-history.js";
const ajv = new Ajv({ strict: false });
const root = fileURLToPath(new URL("../../", import.meta.url));
const contentTypes = {
  ".html": "text/html",
  ".js": "text/javascript",
  ".css": "text/css",
  ".woff2": "font/woff2",
  ".woff": "font/woff",
  ".svg": "image/svg+xml",
};
const serviceSecret = () => {
  const s = process.env.SERVICE_SECRET || "";
  if (s.length < 32)
    fail(503, "Configure SERVICE_SECRET for the platform and agent.");
  return s;
};
const safeEqual = (a, b) => {
  const x = Buffer.from(a || ""),
    y = Buffer.from(b || "");
  return x.length === y.length && x.length > 0 && auth.hash(x) === auth.hash(y);
};
const cookieValue = (req, key) =>
  (req.headers.cookie || "")
    .split(";")
    .map((x) => x.trim())
    .find((x) => x.startsWith(key + "="))
    ?.slice(key.length + 1);
async function body(req, max = 16 * 1024 * 1024) {
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > max) fail(413, "Request too large.");
    chunks.push(chunk);
  }
  try {
    return JSON.parse(Buffer.concat(chunks).toString() || "{}");
  } catch {
    fail(400, "Invalid JSON.");
  }
}
export async function createServer({
  store,
  deliver,
  agentFetch = fetch,
  background = true,
  historySource,
} = {}) {
  process.umask(0o077);
  store =
    store ||
    (await new Store().open(
      process.env.DATABASE_URL ||
        resolve(root, process.env.DATABASE_PATH || "data/aido.sqlite"),
    ));
  await auth.bootstrap(store, defaults);
  const engine = new Engine(store);
  const history = historySource || new ConversationHistory(store);
  const origin = (
    process.env.APP_URL ||
    process.env.RENDER_EXTERNAL_URL ||
    "http://localhost:3000"
  ).replace(/\/$/, "");
  const secure = origin.startsWith("https:");
  const cookie = (value, maxAge = 28800) =>
    `session=${value}; HttpOnly; SameSite=Lax; Path=/; Max-Age=${maxAge}${secure ? "; Secure" : ""}`;
  const dummy = await auth.passwordHash(auth.secret());
  let workerBusy = false;
  const timer = background
    ? setInterval(async () => {
        if (workerBusy) return;
        workerBusy = true;
        try {
          await runJob(store, deliver);
          await drainIndex(store);
        } catch {
        } finally {
          workerBusy = false;
        }
      }, 2000)
    : null;
  timer?.unref();
  const server = http.createServer(async (req, res) => {
    const originalPath = new URL(req.url, origin).pathname;
    observeRequest(originalPath, res);
    let responseActor;
    const send = async (data, status = 200) => {
      if (data?.csrf) data = { ...data, csrf_token: data.csrf };
      if (data?.user && data.csrf)
        data = {
          ...data,
          csrf_token: data.csrf,
          user: { ...data.user, tenant_id: data.user.tenant },
        };
      if (originalPath.startsWith("/api/conversations")) {
        if (originalPath.endsWith("/turn") && status < 400 && responseActor) {
          const threadId = decodeURIComponent(originalPath.split("/")[3]);
          data = await history.page(responseActor, threadId);
          data = {
            ...data,
            messages: oldMessages(
              await restoreReviews(store, responseActor, data.messages),
            ),
          };
        } else if (data?.messages)
          data = { ...data, messages: oldMessages(data.messages) };
      }
      if (
        originalPath.startsWith("/api/actions/") &&
        !originalPath.endsWith("/propose") &&
        status < 400
      )
        data = {
          type: "action_result",
          status: data.applied ? "completed" : "cancelled",
          completed: [],
        };
      if (status >= 400 && data?.error) data = { ...data, detail: data.error };

      res.writeHead(status, { "Content-Type": "application/json" });
      res.end(JSON.stringify(data));
    };
    res.setHeader("Cache-Control", "no-store");
    res.setHeader("X-Content-Type-Options", "nosniff");
    res.setHeader("Referrer-Policy", "no-referrer");
    res.setHeader(
      "Content-Security-Policy",
      "default-src 'self'; img-src 'self' blob:; script-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    );
    try {
      const url = new URL(req.url, origin);
      let p = url.pathname;
      if (p === "/api/features")
        return send({
          FEATURE_GOOGLE_LOGIN:
            !!process.env.GOOGLE_CLIENT_ID &&
            !!process.env.GOOGLE_CLIENT_SECRET &&
            !["0", "false"].includes(process.env.FEATURE_GOOGLE_LOGIN),
          google_login: !!process.env.GOOGLE_CLIENT_ID,
        });
      p = p
        .replace(/^\/api\/conversations(?=\/|$)/, "/api/threads")
        .replace(
          /^\/api\/actions\/([^/]+)\/(confirm|cancel)$/,
          "/api/proposals/$1/$2",
        )
        .replace(/^\/api\/agent\/offers\/files\//, "/api/files/");
      if (p === "/api/auth/invites/validate") p = "/api/invite/exchange";
      if (p === "/api/auth/invites/password") p = "/api/invite/activate";
      if (p === "/api/agent/master.xlsx")
        p = "/api/export/employees/master.xlsx";

      if (p === "/health") return send({ ready: true });
      if (p.startsWith("/internal/")) {
        if (!safeEqual(req.headers.authorization, "Bearer " + serviceSecret()))
          fail(403, "Internal service only.");
        const run = await store.one(
          "SELECT * FROM runs WHERE hash=? AND expires>?",
          auth.hash(req.headers["x-run-capability"] || ""),
          Date.now(),
        );
        if (!run) fail(403, "Agent run expired.");
        const a = await store.one(
          "SELECT u.*,s.csrf,s.hash session_hash FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.hash=? AND s.expires>? AND s.account_version=u.version AND u.disabled=0 AND u.must_change=0",
          run.session_hash,
          Date.now(),
        );
        if (!a) fail(403, "Account changed.");
        if (p === "/internal/schema" && req.method === "GET")
          return send({ tools: functions() });
        if (p === "/internal/tools" && req.method === "POST") {
          const b = await body(req, 50000),
            definition = functions().find((t) => t.function.name === b.name);
          if (
            !definition ||
            !ajv.validate(definition.function.parameters, b.arguments)
          )
            fail(422, "Invalid tool arguments.");
          return send(await tool(engine, a, b.name, b.arguments));
        }
        fail(404, "Internal route unavailable.");
      }
      if (
        req.method === "GET" &&
        (p === "/" || p === "/login" || p.startsWith("/assets/"))
      ) {
        const dist = resolve(root, "frontend/dist"),
          target =
            p === "/" || p === "/login"
              ? resolve(dist, "index.html")
              : resolve(dist, "." + p);
        if (!target.startsWith(dist + "/") || !existsSync(target))
          fail(404, "Build the React frontend first.");
        res.writeHead(200, {
          "Content-Type":
            contentTypes[extname(target)] || "application/octet-stream",
        });
        return res.end(readFileSync(target));
      }
      if (
        !["GET", "HEAD"].includes(req.method) &&
        req.headers.origin !== origin
      )
        fail(403, "Invalid request origin.");
      if (
        [
          "/api/auth/login",
          "/api/invite/exchange",
          "/api/invite/activate",
          "/api/auth/google/start",
          "/api/auth/google/callback",
        ].includes(p)
      ) {
        return await startLogin({
          p,
          req,
          res,
          store,
          send,
          engine,
          cookie,
          dummy,
          body,
          url,
          secure,
          origin,
          cookieValue,
          safeEqual,
        });
      }
      const a = await auth.authenticate(store, cookieValue(req, "session"));
      responseActor = a;
      if (
        !["GET", "HEAD"].includes(req.method) &&
        !safeEqual(req.headers["x-csrf-token"], a.csrf)
      )
        fail(403, "Invalid CSRF token.");
      if (p === "/api/auth/session" && req.method === "GET")
        return send({ user: auth.publicUser(a), csrf: a.csrf });
      if (p === "/api/auth/logout" && req.method === "POST") {
        await store.run("DELETE FROM sessions WHERE hash=?", a.session_hash);
        res.setHeader("Set-Cookie", cookie("", 0));
        return send({ ok: true });
      }
      if (p === "/api/auth/password" && req.method === "POST") {
        const b = await body(req, 10000);
        if (
          !(a.password === "!google-only!" && a.google_sub) &&
          !(await auth.matches(
            String(b.current || b.old_password || ""),
            a.password,
          ))
        )
          fail(403, "Current password is incorrect.");
        await store.batch([
          {
            sql: "UPDATE users SET password=?,must_change=0,version=version+1 WHERE id=?",
            params: [
              await auth.passwordHash(b.password || b.new_password),
              a.id,
            ],
          },
          { sql: "DELETE FROM sessions WHERE user_id=?", params: [a.id] },
        ]);
        res.setHeader("Set-Cookie", cookie("", 0));
        return send({ sign_in_required: true });
      }
      if (a.must_change) fail(403, "Change your temporary password first.");
      if (p === "/api/conversation-home" && req.method === "GET")
        return send(await history.ongoing(a));
      if (
        originalPath.startsWith("/api/agent/documents/") &&
        originalPath.endsWith("/preview")
      ) {
        const key = originalPath.split("/")[4];
        const record = await engine.read(a, "evidence", key);
        p = "/api/files/" + record.blob_id;
      }
      const viewDownload =
        /^\/api\/agent\/views\/([^/]+)\/download\/(csv|xlsx)$/.exec(
          originalPath,
        );
      if (viewDownload) {
        const view = (await engine.config(a)).config.views.find(
          (v) => v.id === viewDownload[1],
        );
        if (!view) fail(404, "View unavailable.");
        p = "/api/export/" + view.entity + "/table." + viewDownload[2];
      }
      const legacyResult = await legacyUi({
        path: originalPath,
        method: req.method,
        url,
        engine,
        actor: a,
        store,
        readBody: () => body(req, 200000),
      });
      if (legacyResult !== undefined) return send(legacyResult);
      if (p === "/api/schema" && req.method === "GET")
        return send({
          ...(await engine.catalog(a)),
          model_providers: modelProviders(),
        });
      if (p === "/api/config" && req.method === "GET") {
        if (
          !blueprint.operations["configuration.publish"].roles.includes(a.role)
        )
          fail(403, "Configuration access denied.");
        return send(await engine.config(a));
      }
      if (p === "/api/config/history" && req.method === "GET") {
        if (
          !blueprint.operations["configuration.restore"].roles.includes(a.role)
        )
          fail(403, "Configuration access denied.");
        return send(
          await store.all(
            "SELECT id,revision,created FROM config_history WHERE tenant=? ORDER BY created DESC",
            a.tenant,
          ),
        );
      }
      if (p === "/api/tools" && req.method === "POST") {
        const b = await body(req, 200000),
          definition = functions().find((t) => t.function.name === b.name);
        if (
          !definition ||
          !ajv.validate(definition.function.parameters, b.arguments)
        )
          fail(422, "Invalid tool arguments.");
        return send(await tool(engine, a, b.name, b.arguments));
      }
      if (p === "/api/proposals" && req.method === "POST") {
        const b = await body(req, 200000);
        return send(await engine.propose(a, b.operation, b.input));
      }
      if (p === "/api/proposals/pending" && req.method === "GET") {
        const pending = await store.all(
          "SELECT id,operation,input FROM proposals WHERE tenant=? AND actor=? AND used=0 AND expires>?",
          a.tenant,
          a.id,
          Date.now(),
        );
        return send(pending);
      }
      if (
        /^\/api\/proposals\/[^/]+\/(confirm|cancel)$/.test(p) &&
        req.method === "POST"
      ) {
        const key = p.split("/")[3];
        if (p.endsWith("/confirm")) return send(await engine.confirm(a, key));
        await store.run(
          "UPDATE proposals SET used=1 WHERE id=? AND tenant=? AND actor=? AND used=0",
          key,
          a.tenant,
          a.id,
        );
        return send({ cancelled: true });
      }
      if (p === "/api/uploads" && req.method === "POST") {
        return await stageUpload({ req, a, engine, store, body, send });
      }
      if (p.startsWith("/api/files/") && req.method === "GET") {
        const b = await store.one(
          "SELECT * FROM blobs WHERE id=? AND tenant=?",
          p.split("/").at(-1),
          a.tenant,
        );
        if (!b) fail(404, "File unavailable.");
        await store.assertFileRead(a, b);
        let allowed = b.actor === a.id;
        if (!allowed) {
          for (const [entity, spec] of Object.entries(blueprint.entities)) {
            if (!spec.read[a.role] || !spec.attachment_fields?.length) continue;
            const rows = await engine.query(a, entity, {}, 50000);
            if (
              rows.some((row) =>
                spec.attachment_fields.some((f) =>
                  f.many
                    ? (row[f.path] || []).some((v) => v[f.id] === b.id)
                    : row[f.path] === b.id,
                ),
              )
            ) {
              allowed = true;
              break;
            }
          }
        }
        if (!allowed) fail(404, "File unavailable.");
        await store.audit(a, "file.read", { id: b.id });
        res.writeHead(200, {
          "Content-Type": b.mime,
          "Content-Disposition": `attachment; filename="${b.filename.replace(/["\r\n]/g, "")}"`,
        });
        return res.end(Buffer.from(b.bytes));
      }
      if (
        /^\/api\/export\/[^/]+\/(master|table)\.(xlsx|csv)$/.test(p) &&
        req.method === "GET"
      ) {
        const [, entity, mode, kind] = p.match(
          /^\/api\/export\/([^/]+)\/(master|table)\.(xlsx|csv)$/,
        );
        const bytes = await engine.export(a, entity, mode === "master", kind);
        res.writeHead(200, {
          "Content-Type":
            kind === "csv"
              ? "text/csv"
              : "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
          "Content-Disposition": `attachment; filename="AI.DO-${mode}.${kind}"`,
        });
        return res.end(bytes);
      }
      if (p === "/api/threads" && req.method === "GET") {
        const listing = await history.list(a);
        return send(
          originalPath.startsWith("/api/conversations")
            ? listing
            : listing.conversations,
        );
      }
      if (p === "/api/threads" && req.method === "POST") {
        const key = id();
        await store.run(
          "INSERT INTO threads(id,tenant,actor,title) VALUES(?,?,?,?)",
          key,
          a.tenant,
          a.id,
          "New conversation",
        );
        return send({ id: key, messages: [] });
      }
      if (/^\/api\/threads\/[^/]+$/.test(p) && req.method === "GET") {
        const key = decodeURIComponent(p.split("/").at(-1));
        const page = await history.page(a, key, url.searchParams.get("cursor"));
        const rendered = await restoreReviews(store, a, page.messages);
        return send({ ...page, messages: rendered });
      }
      if (/^\/api\/threads\/[^/]+\/turn$/.test(p) && req.method === "POST") {
        return await runTurn({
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
        });
      }
      if (p === "/api/jobs" && req.method === "GET") {
        if (!blueprint.account_reads[a.role])
          fail(403, "Delivery access denied.");
        return send(
          await store.all(
            "SELECT id,kind,status,attempts,result FROM jobs WHERE tenant=? ORDER BY available DESC LIMIT 100",
            a.tenant,
          ),
        );
      }
      fail(404, "Route unavailable.");
    } catch (e) {
      if (e.code?.includes("CONSTRAINT") || e.code === "23505")
        return send({ error: "Data conflicts with an existing record." }, 409);
      return send(
        {
          error: e.status
            ? e.message
            : "Request failed. Review your inputs or server configuration.",
        },
        e.status || 500,
      );
    }
  });
  server.on("close", () => {
    if (timer) clearInterval(timer);
    void history.close().catch(() => {});
  });
  return { server, store, engine };
}
if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const { server } = await createServer();
  server.listen(Number(process.env.PORT || 3000), "0.0.0.0", () =>
    console.log("AI.DO platform ready"),
  );
}
