// Expose authorized record queries, proposals and exports.
import { fail, id } from "./store.js";
import { evaluate, path } from "./expressions.js";
import { exportTable } from "./connectors.js";
import {
  scope,
  operationSchema,
  blueprint,
  defaults,
  unpack,
} from "./policy.js";
import { prepare } from "./planner.js";
import { confirm } from "./approval.js";
export {
  blueprint,
  defaults,
  unpack,
  fieldsSchema,
  validateConfig,
} from "./policy.js";
export class Engine {
  constructor(store) {
    this.store = store;
  }
  async config(actor) {
    const row = await this.store.one(
      "SELECT * FROM tenants WHERE id=?",
      actor.tenant,
    );
    if (!row) fail(404, "Company unavailable.");
    const config = JSON.parse(row.config);
    config.access = {
      ...defaults.access,
      ...config.access,
      role_limits: {
        ...defaults.access.role_limits,
        ...config.access?.role_limits,
      },
    };
    return { config, revision: Number(row.revision) };
  }
  async catalog(actor) {
    const { config, revision } = await this.config(actor);
    const permitted = [];
    for (const [key, spec] of Object.entries(blueprint.operations))
      if (
        spec.roles.includes(actor.role) &&
        (await this.store.allowedOperation(actor, key, spec))
      )
        permitted.push({
          id: key,
          label: spec.label,
          schema: operationSchema(spec, config),
        });
    return {
      account_groups: blueprint.account_groups || {},
      company: config.company,
      ...(permitted.some((op) => op.id === "configuration.publish")
        ? { configuration: config }
        : {}),
      revision,
      fields: config.fields,
      documents: config.documents,
      workflows: config.workflows,
      views: config.views,
      entities: Object.entries(blueprint.entities)
        .filter(([, e]) => e.read[actor.role])
        .map(([key, e]) => ({ key, label: e.label })),
      operations: permitted,
    };
  }
  async read(actor, entity, key, { archived = false } = {}) {
    if (!blueprint.entities[entity]) fail(422, "Unknown collection.");
    const row = await this.store.one(
      "SELECT * FROM records WHERE id=? AND tenant=? AND entity=?",
      key,
      actor.tenant,
      entity,
    );
    const record = unpack(row);
    if (!record || (record.archived && !archived))
      fail(404, "Record unavailable.");
    scope(actor, entity, record);
    const nativeScope = await this.store.readPolicy(actor, entity);
    if (nativeScope && !nativeScope(record)) fail(404, "Record unavailable.");
    const spec = blueprint.entities[entity];
    if (
      spec.read[actor.role] === "self" &&
      spec.self_condition &&
      !evaluate(spec.self_condition, { record })
    )
      fail(404, "Record unavailable.");
    return record;
  }
  async query(actor, entity, where = {}, limit = 20, includeArchived = false) {
    if (!blueprint.entities[entity]?.read[actor.role])
      fail(403, "Collection access denied.");
    if (
      includeArchived &&
      blueprint.entities[entity].read[actor.role] === "self"
    )
      fail(403, "Archive access denied.");
    if (
      !Number.isInteger(limit) ||
      limit < 1 ||
      limit > 50000 ||
      !where ||
      typeof where !== "object" ||
      Object.keys(where).length > 20
    )
      fail(422, "Invalid query.");
    let rows = (
      await this.store.all(
        "SELECT * FROM records WHERE tenant=? AND entity=? AND archived=? ORDER BY id",
        actor.tenant,
        entity,
        includeArchived ? 1 : 0,
      )
    ).map(unpack);
    const nativeScope = await this.store.readPolicy(actor, entity);
    rows = rows.filter((row) => {
      if (nativeScope && !nativeScope(row)) return false;
      try {
        scope(actor, entity, row);
        const spec = blueprint.entities[entity];
        if (
          spec.read[actor.role] === "self" &&
          spec.self_condition &&
          !evaluate(spec.self_condition, { record: row })
        )
          return false;
        return Object.entries(where).every(
          ([k, v]) => JSON.stringify(path(row, k)) === JSON.stringify(v),
        );
      } catch {
        return false;
      }
    });
    return rows.slice(0, limit);
  }
  async related(actor, record) {
    const related = {};
    for (const [key, spec] of Object.entries(
      blueprint.entities[record.entity].relations || {},
    )) {
      if (spec.id)
        related[key] = await this.read(
          actor,
          spec.entity,
          evaluate(spec.id, { record }),
        );
      else {
        related[key] = await this.query(
          actor,
          spec.entity,
          evaluate(spec.where, { record }),
          1000,
        );
        if (spec.latest_by) {
          const groups = new Map();
          for (const row of related[key])
            if (
              !groups.has(row[spec.latest_by]) ||
              String(row[spec.order]) >
                String(groups.get(row[spec.latest_by])[spec.order])
            )
              groups.set(row[spec.latest_by], row);
          related[key] = [...groups.values()];
        }
      }
    }
    return related;
  }
  prepare(actor, operation, input) {
    return prepare(this, actor, operation, input);
  }
  async propose(actor, operation, input) {
    const plan = await this.prepare(actor, operation, input);
    const key = id();
    await this.store.run(
      "INSERT INTO proposals(id,tenant,actor,input,operation,epoch,expires) VALUES(?,?,?,?,?,?,?)",
      key,
      actor.tenant,
      actor.id,
      JSON.stringify(input),
      operation,
      plan.epoch,
      Date.now() + 900000,
    );
    return {
      proposal: key,
      ui: {
        kind: "proposal",
        id: key,
        title: blueprint.operations[operation].label,
        changes: plan.changes,
      },
    };
  }
  confirm(actor, key) {
    return confirm(this, actor, key);
  }
  async export(actor, entity, master = false, kind = "xlsx") {
    const rows = await this.query(actor, entity, {}, 50000);
    for (let i = 0; i < rows.length; i++)
      rows[i] = await this.store.redactRecord(actor, rows[i]);
    let columns;
    if (master) {
      if (blueprint.entities[entity].read[actor.role] !== "tenant")
        fail(403, "Master export requires company-wide access.");
      const config = (await this.config(actor)).config;
      columns = [
        "id",
        ...config.fields.filter((f) => !f.archived).map((f) => f.key),
        "status",
        "employment_status",
      ];
      const extras = new Set();
      for (const row of rows) {
        const expand = blueprint.entities[entity].master_expand;
        if (expand) {
          const related = await this.query(
            actor,
            expand.entity,
            { [expand.foreign_key]: row.id },
            1000,
          );
          const latest = new Map();
          for (const d of related.sort((a, b) =>
            String(a[expand.order_field] || "").localeCompare(
              String(b[expand.order_field] || ""),
            ),
          ))
            latest.set(d[expand.group_field], d);
          for (const original of latest.values()) {
            const d = await this.store.redactRecord(actor, original);
            const group = d[expand.group_field];
            row[group] = d[expand.values_field] || {};
            for (const key of Object.keys(row[group]))
              extras.add(group + "." + key);
          }
        }
      }
      columns.push(...[...extras].sort());
    } else columns = Object.keys(blueprint.entities[entity].schema.properties);
    await this.store.audit(actor, "records.export", {
      entity,
      count: rows.length,
    });
    return exportTable(rows, columns, kind);
  }
}
