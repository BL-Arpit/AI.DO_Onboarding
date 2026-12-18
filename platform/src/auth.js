// Verify credentials, manage sessions and throttle authentication.
import {
  randomBytes,
  createHash,
  scryptSync,
  timingSafeEqual,
} from "node:crypto";
import argon2 from "argon2";
import { fail, id } from "./store.js";
export const secret = () => randomBytes(32).toString("hex");
export const hash = (value) => createHash("sha256").update(value).digest("hex");
export async function passwordHash(value) {
  if (typeof value !== "string" || value.length < 12 || value.length > 256)
    fail(422, "Use a password of 12–256 characters.");
  return argon2.hash(value);
}
export async function matches(value, stored) {
  try {
    if (stored.startsWith("$argon2")) return await argon2.verify(stored, value);
    const [salt, hex] = stored.split(":");
    const actual = scryptSync(value, salt, 64),
      expected = Buffer.from(hex, "hex");
    return (
      actual.length === expected.length && timingSafeEqual(actual, expected)
    );
  } catch {
    return false;
  }
}
export const publicUser = (a) => ({
  id: a.id,
  tenant: a.tenant,
  name: a.name,
  email: a.email,
  role: a.role,
  must_change: !!a.must_change,
  has_password: a.password !== "!google-only!",
});
export async function bootstrap(store, config) {
  if (await store.one("SELECT id FROM users LIMIT 1")) return;
  const email = (
    process.env.BOOTSTRAP_EMAIL ||
    process.env.SUPER_ADMIN_EMAIL ||
    ""
  )
    .trim()
    .toLowerCase();
  if (!email.includes("@")) fail(500, "Set BOOTSTRAP_EMAIL.");
  const password = await passwordHash(
    process.env.BOOTSTRAP_PASSWORD || process.env.SUPER_ADMIN_PASSWORD,
  );
  const tenant = id();
  await store.batch([
    {
      sql: "INSERT INTO tenants VALUES(?,?,?,1)",
      params: [tenant, "AI.DO", JSON.stringify(config)],
    },
    {
      sql: "INSERT INTO users(id,tenant,email,name,role,password,must_change) VALUES(?,?,?,?,?,?,0)",
      params: [id(), tenant, email, "Administrator", "super_admin", password],
    },
  ]);
}
export async function throttle(store, subject, max = 10) {
  const since = Date.now() - 900000;
  await store.run("DELETE FROM attempts WHERE created<?", since);
  const row = await store.one(
    "SELECT count(*) n FROM attempts WHERE subject=?",
    subject,
  );
  if (Number(row.n) >= max) fail(429, "Too many attempts. Retry later.");
  await store.run(
    "INSERT INTO attempts VALUES(?,?,?)",
    id(),
    subject,
    Date.now(),
  );
}
export async function authenticate(store, token) {
  const a =
    token &&
    (await store.one(
      "SELECT u.*,s.csrf,s.hash session_hash FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.hash=? AND s.expires>? AND s.account_version=u.version AND u.disabled=0",
      hash(token),
      Date.now(),
    ));
  if (!a) fail(401, "Please sign in.");
  return a;
}
export async function session(store, user) {
  const token = secret(),
    csrf = secret();
  await store.run(
    "INSERT INTO sessions VALUES(?,?,?,?,?)",
    hash(token),
    user.id,
    csrf,
    Date.now() + 28800000,
    user.version,
  );
  return { token, csrf, user: publicUser(user) };
}
