// Apply the template Qwen settings to an existing local environment.
import { readFileSync, writeFileSync, renameSync } from "node:fs";
const env = new URL("../.env", import.meta.url);
const temp = new URL("../.env.qwen.tmp", import.meta.url);
let current = readFileSync(env, "utf8");
const example = readFileSync(
  new URL("../.env.example", import.meta.url),
  "utf8",
);
for (const line of example.split(/\r?\n/)) {
  if (
    !/^(LLM_PROVIDER|OLLAMA_(BASE_URL|MODEL|API_KEY|REQUEST_TIMEOUT_SECONDS|TURN_TIMEOUT_SECONDS))=/.test(
      line,
    )
  )
    continue;
  const key = line.split("=")[0];
  const pattern = new RegExp(
    "^[ \\t]*(?:export[ \\t]+)?" + key + "[ \\t]*=.*$",
    "gm",
  );
  current = pattern.test(current)
    ? current.replace(pattern, () => line)
    : current + "\n" + line + "\n";
}
writeFileSync(temp, current, { mode: 0o600, flag: "wx" });
renameSync(temp, env);
console.log("Updated Qwen settings in .env. Restart the platform and agent.");
