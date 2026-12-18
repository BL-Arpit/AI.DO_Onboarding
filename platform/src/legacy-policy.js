// Translate existing business policies into runtime rules.
// Read both known policy encodings without altering or replacing source rules.
export function policyLayout(columns) {
  if (!columns) return null;
  if (!["tenant_id", "role", "resource", "action"].every((k) => columns.has(k)))
    return "unsupported";
  if (columns.has("spec")) return "compiled";
  if (["scope", "effect", "conditions_json"].every((k) => columns.has(k)))
    return "legacy";
  return "unsupported";
}
export function decodePolicy(row, layout) {
  try {
    if (layout === "compiled") {
      const rule =
        typeof row.spec === "string" ? JSON.parse(row.spec) : row.spec;
      if (!rule || Array.isArray(rule) || typeof rule !== "object")
        throw Error();
      if (rule.effect && !["allow", "deny"].includes(rule.effect))
        throw Error();
      if (rule.scope && !["all", "tenant", "self", "team"].includes(rule.scope))
        throw Error();
      return {
        ...rule,
        effect: rule.effect || "allow",
        scope: rule.scope === "all" ? "tenant" : rule.scope || "tenant",
      };
    }
    const conditions =
      typeof row.conditions_json === "string"
        ? JSON.parse(row.conditions_json)
        : row.conditions_json;
    // The archived schema defines no condition expression language. Do not invent
    // one or silently ignore predicates. Unsupported allows never grant access;
    // unsupported denies conservatively deny the entire matching permission.
    if (
      !conditions ||
      Array.isArray(conditions) ||
      typeof conditions !== "object" ||
      Object.keys(conditions).length
    )
      throw Error();
    if (
      !["allow", "deny"].includes(row.effect) ||
      !["all", "tenant", "self", "team"].includes(row.scope)
    )
      throw Error();
    return {
      effect: row.effect,
      scope: row.scope === "all" ? "tenant" : row.scope,
    };
  } catch {
    return { effect: "deny", scope: "tenant", _unsupported: true };
  }
}
export const resourceAliases = (resource) =>
  ({
    employees: ["employees", "employee"],
    accounts: ["accounts", "account"],
    requests: ["requests", "request"],
    workflows: ["workflows", "workflow"],
  })[resource] || [resource];
export function permitsWithDenials(rules) {
  const denies = rules.filter((r) => r.effect === "deny");
  return rules
    .filter((r) => r.effect === "allow")
    .map((r) => ({ ...r, _denies: denies }));
}
