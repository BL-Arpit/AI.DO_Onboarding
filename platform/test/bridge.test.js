// Regression tests for bridge — Exercise the client, platform and real agent against a simulated provider.
import test from "node:test";
import assert from "node:assert/strict";
import http from "node:http";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { fileURLToPath } from "node:url";
import { Store } from "../src/store.js";
import { createServer } from "../src/server.js";
const listen = (server) =>
  new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
test(
  "React transport → JS platform → real Python pipeline → typed tools → reviewed commit",
  { skip: process.env.RUN_AGENT_INTEGRATION !== "1", timeout: 30000 },
  async () => {
    const captured = [];
    let calls = 0;
    const model = http.createServer(async (req, res) => {
      let raw = "";
      for await (const c of req) raw += c;
      captured.push(JSON.parse(raw));
      const name = calls++ === 0 ? "discover" : "propose_operation";
      const args =
        name === "discover"
          ? { operation: "invite.owner" }
          : {
              operation: "invite.owner",
              input: { name: "Synthetic Owner", email: "owner@bridge.example" },
            };
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(
        JSON.stringify({
          choices: [
            {
              message: {
                content: null,
                tool_calls: [
                  {
                    id: "c" + calls,
                    type: "function",
                    function: { name, arguments: JSON.stringify(args) },
                  },
                ],
              },
            },
          ],
          usage: { total_tokens: 30 },
        }),
      );
    });
    await listen(model);
    const portProbe = http.createServer();
    await listen(portProbe);
    const agentPort = portProbe.address().port;
    await new Promise((r) => portProbe.close(r));
    Object.assign(process.env, {
      BOOTSTRAP_EMAIL: "bridge-admin@example.org",
      BOOTSTRAP_PASSWORD: "synthetic-password-bridge",
      SERVICE_SECRET: "bridge-service-secret-".padEnd(48, "x"),
      APP_URL: "http://bridge.example",
      AGENT_URL: "http://127.0.0.1:" + agentPort,
    });
    const store = await new Store().open(":memory:");
    const { server } = await createServer({ store, background: false });
    await listen(server);
    const base = "http://127.0.0.1:" + server.address().port;
    const child = spawn(
      "python",
      [
        "-m",
        "uvicorn",
        "pipeline:app",
        "--app-dir",
        "agent",
        "--host",
        "127.0.0.1",
        "--port",
        String(agentPort),
      ],
      {
        cwd: fileURLToPath(new URL("../../", import.meta.url)),
        env: {
          ...process.env,
          PLATFORM_INTERNAL_URL: base,
          LLM_BASE_URL: "http://127.0.0.1:" + model.address().port,
          LLM_ALLOW_LOCAL_HTTP: "1",
          LLM_TRUST_ENV: "0",
          LLM_API_KEY: "synthetic-llm-key",
          LLM_MODEL: "synthetic-tool-model",
        },
        stdio: ["ignore", "ignore", "pipe"],
      },
    );
    let logs = "";
    child.stderr.on("data", (c) => (logs += c));
    try {
      let ready = false;
      for (let i = 0; i < 100; i++) {
        try {
          const r = await fetch("http://127.0.0.1:" + agentPort + "/health");
          if (r.ok) {
            ready = true;
            break;
          }
        } catch {}
        await new Promise((r) => setTimeout(r, 40));
      }
      assert(ready, logs);
      const headers = {
        Origin: "http://bridge.example",
        "Content-Type": "application/json",
      };
      const login = await fetch(base + "/api/auth/login", {
        method: "POST",
        headers,
        body: JSON.stringify({
          email: "bridge-admin@example.org",
          password: process.env.BOOTSTRAP_PASSWORD,
        }),
      });
      assert.equal(login.status, 200);
      const auth = await login.json();
      headers.Cookie = login.headers.get("set-cookie").split(";")[0];
      headers["X-CSRF-Token"] = auth.csrf;
      const thread = await (
        await fetch(base + "/api/threads", {
          method: "POST",
          headers,
          body: "{}",
        })
      ).json();
      const turn = await fetch(base + "/api/threads/" + thread.id + "/turn", {
        method: "POST",
        headers,
        body: JSON.stringify({
          text: "Invite Synthetic Owner at owner@bridge.example",
        }),
      });
      assert.equal(turn.status, 200);
      const result = await turn.json();
      assert.equal(
        result.cards[0]?.kind,
        "proposal",
        JSON.stringify(result) +
          "\n" +
          logs +
          "\nprovider calls=" +
          captured.length,
      );
      assert.equal((await store.all("SELECT * FROM users")).length, 1);
      assert.equal((await store.all("SELECT * FROM runs")).length, 0);
      assert(
        !JSON.stringify(captured).includes(process.env.BOOTSTRAP_PASSWORD),
      );
      const confirm = await fetch(
        base + "/api/proposals/" + result.cards[0].id + "/confirm",
        { method: "POST", headers, body: "{}" },
      );
      assert.equal(confirm.status, 200, await confirm.text());
      assert.equal((await store.all("SELECT * FROM users")).length, 2);
      assert.equal(captured.length, 2);
      const loaded = await (
        await fetch(base + "/api/threads/" + thread.id, { headers })
      ).json();
      assert.equal(loaded.messages.at(-1).cards[0].result, "confirm");
    } finally {
      if (child.exitCode === null) {
        child.kill("SIGTERM");
        await once(child, "exit");
      }
      await new Promise((r) => server.close(r));
      await new Promise((r) => model.close(r));
      await store.close();
    }
  },
);
