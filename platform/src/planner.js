// Evaluate operation effects and construct a proposed change set.
import { parse as parseYaml } from "yaml";
import { fail, id } from "./store.js";
import { evaluate, path } from "./expressions.js";
import { passwordHash, secret, hash, publicUser } from "./auth.js";
import { render } from "./connectors.js";
import {
  compareOrder,
  dataOf,
  validate,
  operationSchema,
  blueprint,
  defaults,
  unpack,
  fieldsSchema,
  validateConfig,
} from "./policy.js";
export async function prepare(engine, actor, operation, input) {
  const spec = blueprint.operations[operation];
  if (!spec || !spec.roles.includes(actor.role))
    fail(403, "Operation not permitted.");
  const { config, revision } = await engine.config(actor);
  if (!(await engine.store.allowedOperation(actor, operation, spec)))
    fail(403, "The existing database does not allow this operation.");
  validate(operationSchema(spec, config), input);
  const ctx = {
    actor,
    input,
    config,
    revision,
    steps: {},
    now: new Date().toISOString(),
    today: new Date().toISOString().slice(0, 10),
    record: null,
    related: {},
  };
  const initial = new Map();
  const rows = new Map(),
    users = new Map(),
    blobs = [],
    linked = new Map(),
    jobs = [],
    tenants = [],
    configs = [],
    jobUpdates = [],
    changes = [];
  const get = async (entity, key, allowArchived = false) => {
    if (rows.has(key)) return rows.get(key);
    const row = await engine.read(actor, entity, key, {
      archived: allowArchived,
    });
    rows.set(key, structuredClone(row));
    initial.set(key, structuredClone(row));
    return rows.get(key);
  };
  const relatedProjection = async (record) => {
    const related = {};
    for (const [key, relation] of Object.entries(
      blueprint.entities[record.entity].relations || {},
    )) {
      if (relation.id)
        related[key] = await get(
          relation.entity,
          evaluate(relation.id, { record }),
        );
      else {
        const where = evaluate(relation.where, { record });
        const existing = await engine.query(
          actor,
          relation.entity,
          where,
          1000,
        );
        const combined = new Map(existing.map((r) => [r.id, r]));
        for (const row of rows.values())
          if (
            row.entity === relation.entity &&
            !row.archived &&
            Object.entries(where).every(
              ([k, v]) => JSON.stringify(row[k]) === JSON.stringify(v),
            )
          )
            combined.set(row.id, row);
        related[key] = [...combined.values()];
        if (relation.latest_by) {
          const groups = new Map();
          for (const row of related[key])
            if (
              !groups.has(row[relation.latest_by]) ||
              compareOrder(
                row,
                groups.get(row[relation.latest_by]),
                relation.order,
              ) > 0
            )
              groups.set(row[relation.latest_by], row);
          related[key] = [...groups.values()];
        }
      }
    }
    return related;
  };
  const enter = async (definition, values) => {
    validate(operationSchema(definition, config), values);
    ctx.input = values;
    ctx.steps = {};
    ctx.record = null;
    ctx.related = {};
    if (definition.target) {
      ctx.record = await get(
        definition.target.entity,
        evaluate(definition.target.id, ctx),
        definition.target.allow_archived,
      );
      if (ctx.record.version !== evaluate(definition.target.version, ctx))
        fail(409, "Record changed. Read it again.");
      ctx.related = await relatedProjection(ctx.record);
    }
    const key = Object.entries(blueprint.operations).find(
      ([, candidate]) => candidate === definition,
    )?.[0];
    if (key)
      await engine.store.authorizeOperation(actor, key, ctx.record, values);
    for (const check of definition.checks)
      if (!evaluate(check.test, ctx)) fail(422, check.message);
  };
  await enter(spec, input);
  const resolveStep = (value, results, depth = 0) => {
    if (depth > 40) fail(422, "Plan arguments are too deeply nested.");
    if (Array.isArray(value))
      return value.map((v) => resolveStep(v, results, depth + 1));
    if (value && typeof value === "object") {
      if (
        Object.keys(value).length === 2 &&
        Object.hasOwn(value, "from_step") &&
        Object.hasOwn(value, "field")
      ) {
        if (
          !Number.isInteger(value.from_step) ||
          value.from_step < 0 ||
          value.from_step >= results.length
        )
          fail(422, "Reference an earlier plan step.");
        const found = path(results[value.from_step], value.field);
        if (found === undefined) fail(422, "Plan result field unavailable.");
        return found;
      }
      return Object.fromEntries(
        Object.entries(value).map(([k, v]) => [
          k,
          resolveStep(v, results, depth + 1),
        ]),
      );
    }
    return value;
  };

  const inputUser = async (key) => {
    if (users.has(key)) return users.get(key);
    const u = await engine.store.one(
      "SELECT * FROM users WHERE id=? AND tenant=?",
      key,
      actor.tenant,
    );
    if (!u) fail(404, "Account unavailable.");
    users.set(key, { ...u, _existing: true });
    return users.get(key);
  };
  const canManage = async (u) => {
    await engine.store.authorizeOperation(actor, "account.update", u);
    if (
      (u.id !== actor.id &&
        !(blueprint.account_reads[actor.role] || []).includes(u.role)) ||
      (u.role === "super_admin" && u.id !== actor.id)
    )
      fail(403, "Account management denied.");
    if (blueprint.account_scope[actor.role] === "self" && u.id !== actor.id)
      fail(403, "Account management denied.");
  };
  const recordValidate = (row) => {
    let schema = structuredClone(blueprint.entities[row.entity].schema);
    let data = dataOf(row);
    if (blueprint.entities[row.entity].dynamic_fields) {
      schema.properties = {
        ...schema.properties,
        ...fieldsSchema(config).properties,
      };
      schema.required = [
        ...new Set([...schema.required, ...fieldsSchema(config).required]),
      ];
      const active = new Set(Object.keys(schema.properties));
      data = Object.fromEntries(
        Object.entries(data).filter(([k]) => active.has(k)),
      );
    }
    validate(schema, data);
  };
  const put = async (row) => {
    recordValidate(row);
    for (const field of blueprint.entities[row.entity].acyclic_fields || []) {
      const seen = new Set([row.id]);
      let cursor = row[field],
        depth = 0;
      while (cursor) {
        if (seen.has(cursor) || ++depth > 1000)
          fail(422, "This relationship would contain a cycle.");
        seen.add(cursor);
        const parent =
          rows.get(cursor) ||
          unpack(
            await engine.store.one(
              "SELECT * FROM records WHERE id=? AND tenant=? AND entity=? AND archived=0",
              cursor,
              actor.tenant,
              row.entity,
            ),
          );
        if (!parent) fail(422, "Relationship target unavailable.");
        cursor = parent[field];
      }
    }
    rows.set(row.id, row);
    return row;
  };
  const enqueue = (tenant, kind, payload) => {
    const job = { id: id(), tenant, actor: actor.id, kind, payload };
    jobs.push(job);
    return { id: job.id, status: "queued" };
  };
  const invite = async (p) => {
    const role = p.role,
      tenant = p.tenant || actor.tenant;
    if (!(blueprint.invites[actor.role] || []).includes(role))
      fail(403, "You cannot assign this role.");
    if (tenant !== actor.tenant && !tenants.some((t) => t.id === tenant))
      fail(403, "Company assignment denied.");
    const email = String(p.email || "")
        .trim()
        .toLowerCase(),
      name = String(p.name || "").trim();
    validate({ type: "string", format: "email" }, email);
    if (!name || name.length > 120) fail(422, "Provide an account name.");
    const existing =
      [...users.values()].find((u) => u.email === email) ||
      (await engine.store.one("SELECT * FROM users WHERE email=?", email));
    if (existing) {
      if (
        existing.tenant !== tenant ||
        existing.role !== role ||
        existing.disabled
      )
        fail(409, "Email belongs to an unavailable account.");
      return { id: existing.id, email: existing.email };
    }
    const access = tenant === actor.tenant ? config.access : defaults.access;
    const cap = access.role_limits?.[role];
    if (cap !== null && cap !== undefined) {
      const count = await engine.store.one(
        "SELECT count(*) n FROM users WHERE tenant=? AND role=? AND disabled=0",
        tenant,
        role,
      );
      const planned = [...users.values()].filter(
        (u) =>
          !u._existing && u.tenant === tenant && u.role === role && !u.disabled,
      ).length;
      if (Number(count.n) + planned >= cap) fail(409, "Role capacity reached.");
    }
    const u = {
      id: id(),
      tenant,
      email,
      name,
      role,
      password: await passwordHash(secret()),
      must_change: 1,
      disabled: 0,
      version: 1,
      google_sub: null,
    };
    users.set(u.id, u);
    enqueue(tenant, "invitation", { recipient: u.id });
    changes.push({ kind: "account", name, email, role, action: "invite" });
    return { id: u.id, email };
  };
  const execute = async (step) => {
    const p = evaluate(
      Object.fromEntries(
        Object.entries(step).filter(([k]) => !["command", "as"].includes(k)),
      ),
      ctx,
    );
    let result;
    switch (step.command) {
      case "operation.sequence": {
        const results = [];
        for (const part of p.steps) {
          const child = blueprint.operations[part.operation];
          if (
            !child ||
            !child.roles.includes(actor.role) ||
            child.steps.some((s) => s.command === "operation.sequence")
          )
            fail(403, "Plan step is unavailable.");
          if (child.exclusive && p.steps.length > 1)
            fail(
              422,
              "Apply company or configuration changes separately before dependent actions.",
            );
          await enter(child, resolveStep(part.input, results));
          let value;
          for (const command of child.steps) value = await execute(command);
          results.push(structuredClone(value));
        }
        result = { results };
        break;
      }
      case "record.create": {
        if (!blueprint.entities[p.entity]) fail(422, "Unknown collection.");
        const row = {
          ...p.values,
          id: engine.store.recordId(p.entity, id()),
          entity: p.entity,
          owner: p.owner || actor.id,
          version: 1,
          archived: false,
        };
        result = await put(row);
        break;
      }
      case "record.patch": {
        const row = p.target ? await get(p.entity, p.target) : ctx.record;
        if (!row) fail(422, "No target selected.");
        Object.assign(row, p.values);
        row.version++;
        result = await put(row);
        break;
      }
      case "record.transition": {
        const row = ctx.record,
          workflow = blueprint.entities[row.entity].workflow,
          event = workflow?.events[p.event];
        if (!event || !event.from.includes(row[workflow.field]))
          fail(409, "Transition unavailable in this state.");
        for (const check of event.checks)
          if (!evaluate(check.test, ctx)) fail(422, check.message);
        row[workflow.field] = event.to;
        row.version++;
        result = await put(row);
        break;
      }
      case "record.archive":
        ctx.record.archived = true;
        ctx.record.version++;
        result = ctx.record;
        break;
      case "record.unarchive":
        ctx.record.archived = false;
        ctx.record.version++;
        result = ctx.record;
        break;
      case "account.invite":
        result = await invite(p);
        break;
      case "account.update": {
        const u = await inputUser(p.id);
        await canManage(u);
        for (const k of Object.keys(p.changes || {}))
          if (!["name", "email", "phone"].includes(k))
            fail(422, "Protected account property.");
        if (p.changes?.name) u.name = String(p.changes.name);
        if (p.changes?.email) {
          validate({ type: "string", format: "email" }, p.changes.email);
          u.email = p.changes.email.toLowerCase();
        }
        u.version++;
        result = publicUser(u);
        changes.push({ kind: "account", id: u.id, changes: p.changes });
        break;
      }
      case "account.disable":
      case "account.enable":
      case "account.status":
      case "account.reset":
      case "account.resend": {
        const u = await inputUser(p.id);
        await canManage(u);
        if (u.id === actor.id && step.command !== "account.resend")
          fail(403, "Use the password screen for your own account.");
        if (step.command === "account.reset") {
          u.must_change = 1;
          u.password = await passwordHash(secret());
          enqueue(u.tenant, "invitation", { recipient: u.id });
        }
        if (step.command === "account.resend") {
          if (!u.must_change) fail(409, "Account already activated.");
          enqueue(u.tenant, "invitation", { recipient: u.id });
        }
        if (step.command === "account.disable") u.disabled = 1;
        if (step.command === "account.enable") u.disabled = 0;
        if (step.command === "account.status") u.disabled = p.disabled ? 1 : 0;
        u.version++;
        result = publicUser(u);
        changes.push({ kind: "account", id: u.id, action: step.command });
        break;
      }
      case "account.assign_tenant": {
        const u = await inputUser(p.id);
        if (u.id !== actor.id || !tenants.some((t) => t.id === p.tenant))
          fail(403, "Company assignment denied.");
        u.tenant = p.tenant;
        result = publicUser(u);
        break;
      }
      case "tenant.create": {
        const tenant = {
          id: id(),
          name: p.name,
          config: {
            ...structuredClone(defaults),
            company: { ...defaults.company, name: p.name },
          },
        };
        tenants.push(tenant);
        result = { id: tenant.id, name: tenant.name };
        changes.push({ kind: "company", name: p.name });
        break;
      }
      case "blob.link": {
        const blob = await engine.store.one(
          "SELECT id,tenant,actor,owner,filename,mime,sha FROM blobs WHERE id=? AND tenant=? AND actor=?",
          p.id,
          actor.tenant,
          actor.id,
        );
        if (
          !blob ||
          Date.now() -
            Number(
              (
                await engine.store.one(
                  "SELECT created FROM blobs WHERE id=?",
                  p.id,
                )
              ).created,
            ) >
            86400000
        )
          fail(409, "Upload expired or unavailable.");
        if (p.require_text) {
          const content = await engine.store.one(
            "SELECT text FROM blobs WHERE id=?",
            p.id,
          );
          if (!content?.text?.trim())
            fail(422, "OCR returned no text. Use a clearer document.");
        }
        if (blob.owner && blob.owner !== p.owner)
          fail(409, "File is already linked to another record.");
        linked.set(blob.id, p.owner);
        result = {
          id: blob.id,
          sha: blob.sha,
          filename: blob.filename,
          mime: blob.mime,
        };
        break;
      }
      case "artifact.render": {
        const row = await get(p.entity, p.target);
        const template = config.templates[p.template];
        if (!template) fail(422, "Template unavailable.");
        const files = await render(template, {
          ...ctx,
          record: row,
          template: p.template,
        });
        result = [];
        for (const file of files) {
          const blob = {
            ...file,
            id: id(),
            tenant: actor.tenant,
            actor: actor.id,
            owner: row.owner,
            sha: hash(file.bytes),
            text: "",
          };
          blobs.push(blob);
          result.push({
            id: blob.id,
            filename: blob.filename,
            mime: blob.mime,
          });
        }
        break;
      }
      case "email.enqueue":
        result = enqueue(actor.tenant, "message", { ...p });
        break;
      case "config.publish":
      case "config.restore": {
        if (p.expected !== revision) fail(409, "Configuration changed.");
        let next = p.value;
        if (typeof next === "string") {
          const fenced = next.match(/```(?:json|yaml|yml)\s*\n([\s\S]*?)```/i);
          try {
            next = parseYaml(fenced ? fenced[1] : next, {
              maxAliasCount: 0,
              uniqueKeys: true,
            });
          } catch {
            fail(422, "Settings document must contain valid JSON or YAML.");
          }
        }
        if (step.command === "config.restore") {
          const saved = await engine.store.one(
            "SELECT config FROM config_history WHERE id=? AND tenant=?",
            p.id,
            actor.tenant,
          );
          if (!saved) fail(404, "Configuration version unavailable.");
          next = JSON.parse(saved.config);
        }
        validateConfig(next);
        configs.push(next);
        result = { revision: revision + 1 };
        changes.push({ kind: "configuration", before: config, after: next });
        break;
      }
      case "job.resolve": {
        const job = await engine.store.one(
          "SELECT * FROM jobs WHERE id=? AND tenant=?",
          p.id,
          actor.tenant,
        );
        if (!job || job.status !== p.expected)
          fail(409, "Delivery status changed. Refresh before resolving it.");
        jobUpdates.push({
          id: job.id,
          expected: job.status,
          status: p.status,
        });
        result = { id: job.id, status: p.status };
        changes.push({
          kind: "delivery",
          before: job.status,
          after: p.status,
          id: job.id,
        });
        break;
      }
      case "bulk.import": {
        const b = await engine.store.one(
          "SELECT * FROM blobs WHERE id=? AND actor=? AND tenant=?",
          p.id,
          actor.id,
          actor.tenant,
        );
        if (!b) fail(404, "Workbook unavailable.");
        const parsed = JSON.parse(b.text);
        if (
          !Array.isArray(parsed.rows) ||
          !parsed.rows.length ||
          parsed.rows.length > 100
        )
          fail(422, "Import 1–100 valid rows per reviewed batch.");
        const accepted = [],
          rejected = [...(parsed.rejected || [])];
        for (const row of parsed.rows) {
          try {
            validate(fieldsSchema(config), row.values);
            const email = String(row.values.email || "").toLowerCase();
            if (
              accepted.some((x) => x.values.email.toLowerCase() === email) ||
              (await engine.store.one(
                "SELECT id FROM users WHERE email=?",
                email,
              ))
            )
              fail(409, "Email already exists.");
            accepted.push(row);
          } catch (e) {
            rejected.push({ row: row.row, error: e.message });
          }
        }
        if (!accepted.length) fail(422, "No valid new employee rows.");
        // Execute the configured child recipe, not a dedicated import workflow.
        for (const row of accepted) {
          const oldInput = ctx.input,
            oldSteps = ctx.steps;
          ctx.input = { values: row.values };
          ctx.steps = {};
          for (const child of blueprint.operations[p.operation].steps)
            await execute(child);
          ctx.input = oldInput;
          ctx.steps = oldSteps;
        }
        result = { accepted: accepted.length, rejected };
        changes.push({ kind: "import", ...result });
        break;
      }
      case "workflow.start": {
        const definition = config.workflows[p.definition];
        if (!definition) fail(422, "Workflow unavailable.");
        const first = definition.steps[0];
        result = await put({
          id: engine.store.recordId("workflows", id()),
          entity: "workflows",
          owner: ctx.record.owner,
          version: 1,
          archived: false,
          employee_id: ctx.record.id,
          definition: p.definition,
          state: first.id,
          tasks: [
            {
              step: first.id,
              owner: first.owner,
              status: "open",
              due: new Date(
                Date.now() + (first.due_days || 0) * 86400000,
              ).toISOString(),
            },
          ],
        });
        break;
      }
      case "workflow.advance": {
        const row = ctx.record,
          steps = config.workflows[row.definition]?.steps;
        if (!steps) fail(422, "Workflow unavailable.");
        const at = steps.findIndex((s) => s.id === row.state);
        if (at < 0 || at + 1 >= steps.length) fail(409, "No next step.");
        if (steps[at].owner !== actor.role)
          fail(403, "This step belongs to another role.");
        row.tasks = row.tasks.map((t) => ({ ...t, status: "completed" }));
        row.state = steps[at + 1].id;
        row.tasks.push({
          step: row.state,
          owner: steps[at + 1].owner,
          status: "open",
          due: new Date(
            Date.now() + (steps[at + 1].due_days || 0) * 86400000,
          ).toISOString(),
        });
        row.version++;
        result = await put(row);
        break;
      }
      default:
        fail(422, "Uninstalled connector command.");
    }
    if (step.as) ctx.steps[step.as] = structuredClone(result);
    return result;
  };
  for (const step of spec.steps) await execute(step);
  // Generic uniqueness checks include projected changes and current stored records.
  for (const row of rows.values()) {
    const others = [
      ...(await engine.query(actor, row.entity, {}, 50000)),
      ...rows.values(),
    ].filter((x) => x.id !== row.id && x.entity === row.entity && !x.archived);
    for (const keys of blueprint.entities[row.entity].unique || [])
      if (
        others.some((other) =>
          keys.every(
            (k) => JSON.stringify(other[k]) === JSON.stringify(row[k]),
          ),
        )
      )
        fail(409, "A record with these unique fields already exists.");
    if (
      !initial.has(row.id) ||
      JSON.stringify(initial.get(row.id)) !== JSON.stringify(row)
    )
      changes.push({
        kind: "record",
        entity: row.entity,
        id: row.id,
        before: initial.get(row.id) || null,
        after: row,
      });
  }
  return {
    epoch: revision,
    config,
    rows,
    initial,
    users,
    blobs,
    linked,
    jobs,
    tenants,
    configs,
    jobUpdates,
    changes,
    input,
    operation,
  };
}
