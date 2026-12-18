// Initialize a local environment without replacing existing secrets.
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { randomBytes } from "node:crypto";
const args = process.argv.slice(2),
  email = args[args.indexOf("--email") + 1];
if (
  !args.includes("--email") ||
  !email ||
  !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)
)
  throw Error("Use --email with your administrator email.");
const target = new URL("../.env", import.meta.url);
if (existsSync(target))
  throw Error("An environment file already exists; it was preserved.");
let text = readFileSync(new URL("../.env.example", import.meta.url), "utf8");
text = text
  .replace(/^BOOTSTRAP_EMAIL=.*$/m, "BOOTSTRAP_EMAIL=" + email)
  .replace(
    /^(BOOTSTRAP_PASSWORD|SERVICE_SECRET|POSTGRES_PASSWORD)=GENERATE$/gm,
    (_, key) => key + "=" + randomBytes(32).toString("base64url"),
  );
writeFileSync(target, text, { flag: "wx", mode: 0o600 });
console.log(
  "Private environment created. Open it privately to configure provider access and view the initial password.",
);
