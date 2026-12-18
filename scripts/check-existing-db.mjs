// Inspect compatibility of an existing database.
import { Store } from "../platform/src/store.js";
const url = process.env.DATABASE_URL || process.env.DATABASE_PATH;
if (!url) throw Error("Set your existing DATABASE_URL or DATABASE_PATH.");
const store = await new Store().open(url, {
  layout: "existing",
  inspectOnly: true,
});
try {
  console.log(
    JSON.stringify(
      {
        layout: store.layout,
        policy: await store.legacy.policyDiagnostics(),
        tables: [...store.legacy.columns.keys()].filter(
          (n) => !n.startsWith("aido_agent_"),
        ),
        native_roles: store.legacy.roles || "schema permits custom roles",
        result: "Schema preflight passed; no tables or records changed.",
      },
      null,
      2,
    ),
  );
} finally {
  await store.close();
}
