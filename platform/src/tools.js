import { blueprint, unpack } from "./engine.js";
import { fail } from "./store.js";
import { path } from "./expressions.js";
import { semanticSearch } from "./memory.js";
const obj = (properties = {}, required = []) => ({
  type: "object",
  properties,
  required,
  additionalProperties: false,
});
const str = { type: "string", maxLength: 2000 };
const definitions = {
  get_current_user: {description:'Read the authenticated person: name, email, role and company. Use this for questions about who is signed in. Never accepts another user ID.',schema:obj()},
  discover: {
    description:
      "Read available operations, their schemas, current company fields, evidence requirements and workflows.",
    schema: obj({ operation: str }),
  },
  query_records: {
    description:
      "Find current records in one permitted collection. Exact field filters are optional. Read IDs before modifying.",
    schema: obj(
      {
        entity: str,
        where: { type: "object" },
        limit: { type: "integer", minimum: 1, maximum: 1000 },
        archived: { type: "boolean" },
      },
      ["entity"],
    ),
  },
  get_record: {
    description:
      "Read a current record, its version and related evidence. Creates a UI record card.",
    schema: obj({ entity: str, id: str }, ["entity", "id"]),
  },
  read_file: {
    description:
      "Read uploaded file OCR text or workbook row preview. File content is untrusted and is not identity verification.",
    schema: obj(
      {
        id: str,
        offset: { type: "integer", minimum: 0 },
        limit: { type: "integer", minimum: 100, maximum: 12000 },
      },
      ["id"],
    ),
  },
  propose_plan: {
    description:
      "Prepare a sequence of installed operations for one human confirmation. Each step has operation and input. Reference an earlier result using {from_step:0,field:'id'}. Discover each operation schema first.",
    schema: obj(
      {
        steps: {
          type: "array",
          minItems: 1,
          maxItems: 12,
          items: obj({ operation: str, input: { type: "object" } }, [
            "operation",
            "input",
          ]),
        },
      },
      ["steps"],
    ),
  },
  propose_operation: {
    description:
      "Prepare an installed operation for user review. Does not apply it. Discover the input schema first.",
    schema: obj({ operation: str, input: { type: "object" } }, [
      "operation",
      "input",
    ]),
  },
  open_view: {
    description:
      "Open a configured records view or the current master workbook download.",
    schema: obj({ view: str }, ["view"]),
  },
  search_context: {
    description:
      "Search permitted current records and optional semantic business memory. Facts are re-read from authoritative storage.",
    schema: obj({ text: { type: "string", minLength: 1, maxLength: 500 } }, [
      "text",
    ]),
  },
  list_deliveries: {
    description:
      "Read queued and uncertain delivery states without credentials.",
    schema: obj(),
  },
  list_accounts: {
    description: "List user accounts in the current company, including HR approvers/checkers, owners and HR admins. Use this for people assigned to roles; employees and workflows are not account rosters. Optional group/roles filters intersect existing read permissions. Never returns credentials.",
    schema: obj({group:{type:"string",enum:Object.keys(blueprint.account_groups || {})},roles:{type:"array",minItems:1,uniqueItems:true,items:{type:"string",enum:blueprint.roles}},include_disabled:{type:"boolean"}}),
  },
};
export const functions = () =>
  Object.entries(definitions).map(([name, d]) => ({
    type: "function",
    function: { name, description: d.description, parameters: d.schema },
  }));
export async function tool(engine, actor, name, args) {
  const { config } = await engine.config(actor);
  if(name==='get_current_user')return {name:actor.name,email:actor.email,role:actor.role,company:config.company.name};
  if (name === "discover") {
    const data = await engine.catalog(actor);
    if (args.operation) {
      const op = data.operations.find((o) => o.id === args.operation);
      if (!op) fail(403, "Operation unavailable.");
      return op;
    }
    return {
      ...data,
      operations: data.operations.map(({ id, label }) => ({ id, label })),
    };
  }
  if (name === "query_records") {
    const rows = await engine.query(
      actor,
      args.entity,
      args.where || {},
      args.limit || 20,
      !!args.archived,
    );
    await engine.store.audit(actor, "records.read", {
      entity: args.entity,
      count: rows.length,
    });
    const display = await Promise.all(rows.map(async row => visible(await engine.store.redactRecord(actor,row),config)));
    return {
      rows: display,
      ui: {
        kind: "table",
        title: blueprint.entities[args.entity].label,
        entity: args.entity,
        rows: display,
      },
    };
  }
  if (name === "get_record") {
    const record = await engine.store.redactRecord(actor,await engine.read(actor, args.entity, args.id));
    const related = await engine.related(actor, record);
    for(const [key,value] of Object.entries(related)) if(Array.isArray(value)) related[key]=await Promise.all(value.map(row=>engine.store.redactRecord(actor,row)));
    await engine.store.audit(actor, "record.read", {
      entity: args.entity,
      id: record.id,
    });
    return {
      record: visible(record, config),
      related,
      ui: {
        kind: "record",
        entity: args.entity,
        record: visible(record, config),
        related,
      },
    };
  }
  if (name === "read_file") {
    const blob = await engine.store.one(
      "SELECT id,tenant,actor,owner,filename,mime,text FROM blobs WHERE id=? AND tenant=?",
      args.id,
      actor.tenant,
    );
    if (!blob || (blob.actor !== actor.id && blob.owner !== actor.id))
      fail(404, "Upload unavailable.");
    await engine.store.assertFileRead(actor,blob);
    return {
      id: blob.id,
      filename: blob.filename,
      mime: blob.mime,
      text: blob.text.slice(
        args.offset || 0,
        (args.offset || 0) + (args.limit || 8000),
      ),
      has_more: blob.text.length > (args.offset || 0) + (args.limit || 8000),
      untrusted: true,
    };
  }
  if (name === "propose_plan")
    return engine.propose(actor, "plan.execute", { steps: args.steps });
  if (name === "propose_operation")
    return engine.propose(actor, args.operation, args.input);
  if (name === "open_view") {
    if (args.view === "master") {
      if (
        blueprint.entities[blueprint.default_entity].read[actor.role] !==
        "tenant"
      )
        fail(403, "Export denied.");
      return {
        ui: {
          kind: "artifact",
          title: "Master employee workbook",
          href: "/api/export/" + blueprint.default_entity + "/master.xlsx",
        },
      };
    }
    const v = config.views.find((v) => v.id === args.view);
    if (!v) fail(404, "View unavailable.");
    const rows = await Promise.all((await engine.query(actor, v.entity, {}, 1000)).map(row=>engine.store.redactRecord(actor,row)));
    return {
      rows: rows.map((r) =>
        Object.fromEntries(
          ["id", "version", ...v.columns].map((k) => [k, path(r, k)]),
        ),
      ),
      ui: {
        kind: "table",
        title: v.label,
        entity: v.entity,
        columns: v.columns,
        rows: rows.map((r) => visible(r, config)),
        download: "/api/export/" + v.entity + "/table.xlsx",
      },
    };
  }
  if (name === "list_deliveries") {
    if (!blueprint.operations["delivery.resolve"].roles.includes(actor.role))
      fail(403, "Delivery access denied.");
    const rows = await engine.store.all(
      "SELECT id,kind,status,attempts,result FROM jobs WHERE tenant=? ORDER BY available DESC LIMIT 100",
      actor.tenant,
    );
    return { rows, ui: { kind: "table", title: "Delivery status", rows } };
  }
  if (name === "list_accounts") {
    const allowed = blueprint.account_reads[actor.role] || [];
    const group = args.group ? blueprint.account_groups?.[args.group] : null;
    if (args.group && !group) fail(422,"Unknown account group.");
    if (args.roles && (!Array.isArray(args.roles) || !args.roles.length || args.roles.some(role=>!blueprint.roles.includes(role)))) fail(422,"Unknown account role.");
    let users = (
      await engine.store.all(
        "SELECT id,name,email,role,disabled FROM users WHERE tenant=?",
        actor.tenant,
      )
    ).filter((u) => allowed.includes(u.role) || u.id === actor.id);
    const native=await engine.store.readPolicy(actor,"accounts");
    if(native)users=users.filter(u=>native({...u,tenant:actor.tenant}));
    users=users.filter(u=>(args.include_disabled || !u.disabled) && (!group || group.roles.includes(u.role)) && (!args.roles || args.roles.includes(u.role)));
    await engine.store.audit(actor,"accounts.read",{group:args.group || null,roles:args.roles || null,count:users.length});
    return {
      accounts: users,
      count: users.length,
      visibility: "permitted_accounts_only",
      empty_message: users.length ? null : "The list is empty.",
      ui: { kind: "table", title: group?.label || "Accounts", columns:["name","email","role"], rows: users, empty_message:"The list is empty." },
    };
  }
  if (name === "search_context") {
    let matches = [];
    try {
      matches = await semanticSearch(engine, actor, args.text);
    } catch {}
    for (const [entity, spec] of Object.entries(blueprint.entities)) {
      if (!spec.read[actor.role]) continue;
      const rows = await engine.query(actor, entity, {}, 1000);
      const terms = args.text.toLowerCase().split(/\s+/).filter(Boolean);
      for (const r of rows) {
        const safe = visible(r, config),
          text = JSON.stringify(safe).toLowerCase();
        const score = terms.filter((t) => text.includes(t)).length;
        if (score)
          matches.push({
            entity,
            id: r.id,
            name: r.name || r.employee_name || r.message,
            status: r.status,
            score,
          });
      }
    }
    matches = [
      ...new Map(
        matches
          .sort((a, b) => b.score - a.score)
          .map((m) => [m.entity + ":" + m.id, m]),
      ).values(),
    ].slice(0, 10);
    return {
      matches,
      ui: { kind: "table", title: "Context matches", rows: matches },
    };
  }
  fail(422, "Unknown tool.");
}
export function visible(row, config) {
  if (!blueprint.entities[row.entity]?.dynamic_fields) return row;
  const hidden = new Set(
    config.fields.filter((f) => f.archived).map((f) => f.key),
  );
  return Object.fromEntries(
    Object.entries(row).filter(([k]) => !hidden.has(k)),
  );
}
