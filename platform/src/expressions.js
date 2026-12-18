// Evaluate declarative workflow expressions.
// Small data expression interpreter. No eval, imports, generated code or SQL.
import { fail } from "./store.js";
const forbidden = new Set(["__proto__", "prototype", "constructor"]);
export function path(object, key) {
  let value = object;
  for (const part of String(key).split(".")) {
    if (forbidden.has(part)) fail(422, "Invalid data path.");
    value = value?.[part];
  }
  return value;
}
export function evaluate(expr, context, depth = 0) {
  if (depth > 40) fail(422, "Expression is too deeply nested.");
  if (expr === null || typeof expr !== "object") return expr;
  if (Array.isArray(expr))
    return expr.map((x) => evaluate(x, context, depth + 1));
  if (Object.keys(expr).length === 1 && Object.hasOwn(expr, "$"))
    return path(context, expr.$);
  if (Object.keys(expr).length === 1 && Object.hasOwn(expr, "$merge"))
    return Object.assign(
      {},
      ...expr.$merge.map((x) => evaluate(x, context, depth + 1)),
    );
  if (Object.hasOwn(expr, "op")) {
    const ev = (x) => evaluate(x, context, depth + 1),
      args = (expr.args || []).map(ev);
    switch (expr.op) {
      case "eq":
        return JSON.stringify(args[0]) === JSON.stringify(args[1]);
      case "ne":
        return JSON.stringify(args[0]) !== JSON.stringify(args[1]);
      case "and":
        return args.every(Boolean);
      case "or":
        return args.some(Boolean);
      case "not":
        return !args[0];
      case "in":
        return Array.isArray(args[1]) && args[1].includes(args[0]);
      case "gte":
        return args[0] >= args[1];
      case "gt":
        return args[0] > args[1];
      case "lt":
        return args[0] < args[1];
      case "present":
        return args[0] !== undefined && args[0] !== null && args[0] !== "";
      case "flatten":
        return (args[0] || []).flat();
      case "len":
        return args[0]?.length || 0;
      case "distinct":
        return [
          ...new Set(
            (args[0] || []).map((x) => (expr.key ? path(x, expr.key) : x)),
          ),
        ];
      case "normalize":
        return String(args[0] || "")
          .normalize("NFKC")
          .toLowerCase()
          .replace(/[^\p{L}\p{N}]+/gu, " ")
          .trim();
      case "concat":
        return args.join("");
      case "coalesce":
        return args.find((x) => x !== undefined && x !== null && x !== "");
      case "sum":
        return (args[0] || []).reduce(
          (n, x) => n + Number(expr.key ? path(x, expr.key) : x),
          0,
        );
      case "pick":
        return Object.fromEntries(
          (expr.keys || [])
            .filter((k) => Object.hasOwn(args[0] || {}, k))
            .map((k) => [k, args[0][k]]),
        );
      case "filter":
        return (ev(expr.list) || []).filter((item) =>
          evaluate(
            expr.test,
            { ...context, [expr.as || "item"]: item },
            depth + 1,
          ),
        );
      case "every":
        return (ev(expr.list) || []).every((item) =>
          evaluate(
            expr.test,
            { ...context, [expr.as || "item"]: item },
            depth + 1,
          ),
        );
      case "some":
        return (ev(expr.list) || []).some((item) =>
          evaluate(
            expr.test,
            { ...context, [expr.as || "item"]: item },
            depth + 1,
          ),
        );
      case "map":
        return (ev(expr.list) || []).map((item) =>
          evaluate(
            expr.value,
            { ...context, [expr.as || "item"]: item },
            depth + 1,
          ),
        );
      default:
        fail(422, "Unknown expression operator.");
    }
  }
  return Object.fromEntries(
    Object.entries(expr).map(([k, v]) => {
      if (forbidden.has(k)) fail(422, "Invalid object key.");
      return [k, evaluate(v, context, depth + 1)];
    }),
  );
}
