// Start the agent and platform together and coordinate shutdown.
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
const port = process.env.PORT || "10000";
const env = {
  ...process.env,
  DATABASE_LAYOUT: process.env.DATABASE_LAYOUT || "existing",
  SERVICE_SECRET: process.env.SERVICE_SECRET || randomBytes(32).toString("hex"),
  AGENT_URL: "http://127.0.0.1:8001",
  PLATFORM_INTERNAL_URL: `http://127.0.0.1:${port}`,
  PORT: port,
};
const children = [
  spawn(
    process.env.PYTHON || "python",
    [
      "-m",
      "uvicorn",
      "pipeline:app",
      "--app-dir",
      "agent",
      "--host",
      "127.0.0.1",
      "--port",
      "8001",
    ],
    { env, stdio: "inherit" },
  ),
  spawn(process.execPath, ["platform/src/server.js"], {
    env,
    stdio: "inherit",
  }),
];
let stopping = false;
function stop(code = 0) {
  if (stopping) return;
  stopping = true;
  for (const child of children) child.kill("SIGTERM");
  setTimeout(() => {
    for (const child of children) child.kill("SIGKILL");
    process.exit(code);
  }, 5000).unref();
  process.exitCode = code;
}
for (const child of children) {
  child.on("error", () => stop(1));
  child.on("exit", (code) => stop(code || 0));
}
process.on("SIGTERM", () => stop());
process.on("SIGINT", () => stop());
