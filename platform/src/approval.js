// Revalidate a reviewed plan and commit its changes atomically.
import { fail, id } from "./store.js";
import { dataOf, sql } from "./policy.js";
export async function confirm(engine, actor, key) {
  const p = await engine.store.one(
    "SELECT * FROM proposals WHERE id=? AND tenant=? AND actor=?",
    key,
    actor.tenant,
    actor.id,
  );
  if (!p || p.used || Number(p.expires) < Date.now())
    fail(409, "Proposal expired or already applied.");
  const current = await engine.config(actor);
  if (current.revision !== Number(p.epoch))
    fail(409, "Workspace changed. Prepare a fresh proposal.");
  const plan = await engine.prepare(actor, p.operation, JSON.parse(p.input));
  const statements = [
    {
      ...sql(
        "SELECT id FROM users WHERE id=? AND tenant=? AND role=? AND version=? AND disabled=0 AND must_change=0",
        actor.id,
        actor.tenant,
        actor.role,
        actor.version,
      ),
      expect: 1,
    },
    {
      ...sql(
        "UPDATE tenants SET revision=revision+1 WHERE id=? AND revision=?",
        actor.tenant,
        plan.epoch,
      ),
      expect: 1,
    },
    {
      ...sql("UPDATE proposals SET used=1 WHERE id=? AND used=0", key),
      expect: 1,
    },
  ];
  for (const t of plan.tenants)
    statements.push(
      sql(
        "INSERT INTO tenants VALUES(?,?,?,1)",
        t.id,
        t.name,
        JSON.stringify(t.config),
      ),
    );
  for (const row of plan.rows.values()) {
    if (plan.initial.has(row.id)) {
      const old = plan.initial.get(row.id);
      statements.push({
        ...sql(
          "UPDATE records SET data=?,version=?,archived=? WHERE id=? AND tenant=? AND version=? AND entity=?",
          JSON.stringify(dataOf(row)),
          row.version,
          row.archived ? 1 : 0,
          row.id,
          actor.tenant,
          old.version,
          row.entity,
        ),
        expect: 1,
      });
    } else
      statements.push(
        sql(
          "INSERT INTO records VALUES(?,?,?,?,?,?,?)",
          row.id,
          actor.tenant,
          row.entity,
          row.owner,
          JSON.stringify(dataOf(row)),
          row.version,
          row.archived ? 1 : 0,
        ),
      );
  }
  for (const row of plan.rows.values())
    statements.push(
      sql(
        "INSERT INTO context_outbox(id,tenant) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET revision=context_outbox.revision+1",
        row.id,
        actor.tenant,
      ),
    );
  for (const u of plan.users.values()) {
    if (u._existing) {
      statements.push(
        sql(
          "UPDATE users SET tenant=?,email=?,name=?,password=?,must_change=?,disabled=?,version=? WHERE id=?",
          u.tenant,
          u.email,
          u.name,
          u.password,
          u.must_change,
          u.disabled,
          u.version,
          u.id,
        ),
      );
      if (u.version !== actor.version || u.id !== actor.id)
        statements.push(
          sql(
            "DELETE FROM sessions WHERE user_id=? AND account_version<>?",
            u.id,
            u.version,
          ),
        );
    } else
      statements.push(
        sql(
          "INSERT INTO users VALUES(?,?,?,?,?,?,?,?,?,?)",
          u.id,
          u.tenant,
          u.email,
          u.name,
          u.role,
          u.password,
          u.must_change,
          u.disabled,
          u.version,
          u.google_sub,
        ),
      );
  }
  for (const b of plan.blobs)
    statements.push(
      sql(
        "INSERT INTO blobs VALUES(?,?,?,?,?,?,?,?,?,?)",
        b.id,
        b.tenant,
        b.actor,
        b.owner,
        b.filename,
        b.mime,
        b.bytes,
        b.sha,
        b.text,
        Date.now(),
      ),
    );
  for (const [key, owner] of plan.linked)
    statements.push(
      sql(
        "UPDATE blobs SET owner=? WHERE id=? AND tenant=?",
        owner,
        key,
        actor.tenant,
      ),
    );
  for (const j of plan.jobs)
    statements.push(
      sql(
        "INSERT INTO jobs(id,tenant,actor,kind,payload,status,available) VALUES(?,?,?,?,?,'pending',?)",
        j.id,
        j.tenant,
        j.actor,
        j.kind,
        JSON.stringify(j.payload),
        Date.now(),
      ),
    );
  for (const j of plan.jobUpdates)
    statements.push({
      ...sql(
        "UPDATE jobs SET status=?,attempts=0,available=?,lease=0,result=? WHERE id=? AND tenant=? AND status=?",
        j.status,
        Date.now(),
        JSON.stringify({ operator: actor.id, mailbox_checked: true }),
        j.id,
        actor.tenant,
        j.expected,
      ),
      expect: 1,
    });
  if (plan.configs.length) {
    statements.push(
      sql(
        "INSERT INTO config_history VALUES(?,?,?,?,?)",
        id(),
        actor.tenant,
        plan.epoch,
        JSON.stringify(plan.config),
        Date.now(),
      ),
    );
    statements.push(
      sql(
        "UPDATE tenants SET config=?,name=? WHERE id=?",
        JSON.stringify(plan.configs.at(-1)),
        plan.configs.at(-1).company.name,
        actor.tenant,
      ),
    );
  }
  const result = {
    applied: true,
    operation: p.operation,
    changes: plan.changes,
  };
  statements.push(
    sql(
      "UPDATE proposals SET result=? WHERE id=?",
      JSON.stringify(result),
      key,
    ),
    sql(
      "INSERT INTO audit VALUES(?,?,?,?,?,?)",
      id(),
      actor.tenant,
      actor.id,
      "operation.applied",
      JSON.stringify({ operation: p.operation, proposal: key }),
      Date.now(),
    ),
  );
  try {
    await engine.store.batch(statements);
  } catch (e) {
    if (e.status) throw e;
    fail(409, "Commit conflicted. Refresh and prepare a new proposal.");
  }
  return result;
}
