// Load business definitions and validate configuration, scopes and schemas.
import { readFileSync } from "node:fs";
import Ajv from "ajv";
import formats from "ajv-formats";
import { fail } from "./store.js";
const ajv = new Ajv({ allErrors: true, strict: false });
formats(ajv);
export const compareOrder = (a, b, order) => {
  for (const key of Array.isArray(order) ? order : [order]) {
    const x = a[key] ?? "",
      y = b[key] ?? "";
    const n =
      typeof x === "number" && typeof y === "number"
        ? x - y
        : String(x).localeCompare(String(y));
    if (n) return n;
  }
  return 0;
};
export const blueprint = JSON.parse(
  readFileSync(new URL("../../config/blueprint.json", import.meta.url), "utf8"),
);
export const defaults = JSON.parse(
  readFileSync(new URL("../../config/company.json", import.meta.url), "utf8"),
);
export const unpack = (row) =>
  row
    ? {
        ...JSON.parse(row.data),
        id: row.id,
        entity: row.entity,
        owner: row.owner,
        version: row.version,
        archived: !!row.archived,
      }
    : null;
export const envelope = new Set([
  "id",
  "entity",
  "owner",
  "version",
  "archived",
]);
export const dataOf = (row) =>
  Object.fromEntries(
    Object.entries(row).filter(([k, v]) => !envelope.has(k) && v !== undefined),
  );
export const sql = (sql, ...params) => ({ sql, params });
export function validate(schema, data) {
  const check = ajv.compile(schema);
  if (!check(data))
    fail(422, ajv.errorsText(check.errors, { separator: "; " }));
}
export function scope(actor, entity, record) {
  const rule = blueprint.entities[entity]?.read[actor.role];
  if (!rule || (rule === "self" && record.owner !== actor.id))
    fail(404, "Record unavailable.");
}
export function fieldsSchema(config, required = true) {
  const properties = {};
  for (const f of config.fields.filter((f) => !f.archived)) {
    properties[f.key] = {
      type: f.type || "string",
      ...(f.format ? { format: f.format } : {}),
      ...(Array.isArray(f.enum) ? { enum: f.enum } : {}),
      ...(f.required ? { minLength: 1 } : {}),
    };
  }
  return {
    type: "object",
    properties,
    required: required
      ? config.fields.filter((f) => f.required && !f.archived).map((f) => f.key)
      : [],
    additionalProperties: false,
  };
}
export function operationSchema(spec, config) {
  const result = structuredClone(spec.schema);
  for (const key of spec.field_inputs || [])
    result.properties[key] = fieldsSchema(config, key === "values");
  return result;
}
export function validateConfig(config) {
  if (
    !config ||
    typeof config !== "object" ||
    Object.keys(config).some((k) => !Object.hasOwn(defaults, k))
  )
    fail(422, "Unsupported company configuration section.");
  if (
    !config.company?.name ||
    typeof config.company.name !== "string" ||
    config.company.name.length > 160 ||
    !Array.isArray(config.fields) ||
    config.fields.length > 100 ||
    !Array.isArray(config.documents) ||
    !config.templates ||
    !Array.isArray(config.views) ||
    !config.workflows
  )
    fail(422, "Invalid company configuration.");
  if (config.access !== undefined) {
    validate(
      {
        type: "object",
        additionalProperties: false,
        required: ["role_limits", "require_different_maker"],
        properties: {
          role_limits: {
            type: "object",
            propertyNames: {
              enum: [
                ...new Set(
                  Object.keys(blueprint.invites).concat(
                    ...Object.values(blueprint.invites),
                  ),
                ),
              ],
            },
            additionalProperties: {
              anyOf: [
                { type: "null" },
                {
                  type: "integer",
                  minimum: 1,
                  maximum: Number.MAX_SAFE_INTEGER,
                },
              ],
            },
          },
          require_different_maker: { type: "boolean" },
        },
      },
      config.access,
    );
  }
  const keys = new Set();
  for (const f of config.fields) {
    if (
      !/^[a-z][a-z0-9_]{0,59}$/.test(f.key) ||
      keys.has(f.key) ||
      ["constructor", "prototype", "__proto__"].includes(f.key) ||
      envelope.has(f.key) ||
      blueprint.protected_fields.includes(f.key) ||
      !["string", "number", "boolean"].includes(f.type)
    )
      fail(422, "Invalid or protected company field.");
    keys.add(f.key);
  }
  for (const k of blueprint.identity_fields)
    if (
      !config.fields.some(
        (f) => f.key === k && !f.archived && f.required && f.type === "string",
      )
    )
      fail(422, "Keep required name and email identity fields.");
  const types = new Set();
  for (const g of config.documents) {
    if (
      !Array.isArray(g.types) ||
      !Number.isInteger(g.minimum) ||
      g.minimum < 0 ||
      g.minimum > g.types.length ||
      g.types.length > 30
    )
      fail(422, "Invalid document requirement.");
    for (const t of g.types) {
      if (
        typeof t !== "string" ||
        !/^[A-Za-z][A-Za-z0-9_]{0,59}$/.test(t) ||
        ["constructor", "prototype", "__proto__"].includes(t) ||
        types.has(t)
      )
        fail(422, "Document types must be distinct across groups.");
      types.add(t);
    }
  }
  for (const def of Object.values(config.workflows)) {
    if (
      !Array.isArray(def.steps) ||
      !def.steps.length ||
      def.steps.length > 30 ||
      def.steps.some((s) => !s.id || !blueprint.roles.includes(s.owner))
    )
      fail(422, "Invalid workflow definition.");
  }
  if (
    Object.values(config.templates).some(
      (v) => typeof v !== "string" || v.length > 30000,
    )
  )
    fail(422, "Invalid document template.");
  if (JSON.stringify(config).length > 150000)
    fail(422, "Company configuration is too large.");
}
