// Adapt older client operations and cards to the current API.
// Wire the original React screens to the current authenticated generic engine.
import { blueprint, validateConfig } from "./engine.js";
import { tool } from "./tools.js";
import { fail } from "./store.js";
const human = (s) => String(s || "").replaceAll("_", " ");
export function oldCard(card) {
  if (card.kind === "historical")
    return { type: "attachment_result", title: card.title, message: card.text };
  if (card.kind === "proposal")
    return {
      type: "action_proposal",
      token: card.id,
      steps: [{ action: card.title || "proposed change" }],
      dry_run: [
        {
          count: card.changes?.length || 0,
          sample: (card.changes || []).map((c) => ({
            name: c.after?.name || c.label || c.id || c.entity,
          })),
        },
      ],
      unchanged: ["unrelated records"],
      ...(card.result
        ? {
            type: "action_result",
            status:
              card.result === "confirm"
                ? "completed"
                : card.result === "cancel"
                  ? "cancelled"
                  : "expired",
          }
        : {}),
    };
  if (card.kind === "table") return { type: "runtime_table", ...card };
  if (card.kind === "record") return { type: "runtime_record", ...card };
  if (card.kind === "artifact") return { type: "runtime_artifact", ...card };
  return {
    type: "attachment_result",
    title: card.title,
    message: card.text || card.message,
  };
}
export function oldMessages(messages) {
  return messages.map((m) => ({
    ...m,
    text: m.content ?? m.text,
    data: (m.cards || []).map(oldCard),
  }));
}
export function uiCompany(config) {
  return {
    ...config.company,
    fields: config.fields.map((f) => ({
      ...f,
      id: f.id || f.key,
      type:
        f.format || (f.enum ? "choice" : f.type === "string" ? "text" : f.type),
    })),
    documents: config.documents.map((d) => ({
      ...d,
      label: d.label || human(d.id),
    })),
    steps: (config.workflows.onboarding?.steps || []).map((s) => ({
      ...s,
      label: s.label || human(s.id),
    })),
    views: config.views,
    roles: Object.keys(blueprint.account_reads),
  };
}
const md = (c) =>
  [
    "# About the company",
    `Company name: ${c.name}`,
    `Address: ${c.address || ""}`,
    "",
    "# Employee details we collect",
    ...c.fields
      .filter((f) => !f.archived)
      .map(
        (f) =>
          `- ${f.label} (${f.type}${f.required ? "; required" : ""}${f.private ? "; private" : ""}${f.enum?.length ? "; choose from: " + f.enum.join(", ") : ""})`,
      ),
    "",
    "# Documents we ask for",
    ...c.documents.map(
      (d) => `- ${d.label}: Any ${d.minimum} of: ${d.types.join(", ")}`,
    ),
    "",
    "# Steps for a new employee",
    ...c.steps.map((s, i) => `${i + 1}. ${s.label} (owner: ${s.owner})`),
    "",
    "# Lists I want to see",
    ...c.views.map(
      (v) =>
        `- ${v.label}: ${v.columns.map((k) => c.fields.find((f) => f.key === k)?.label || k).join(", ")}`,
    ),
  ].join("\n") + "\n";
function settingsFromDraft(config, b) {
  if (!b.company)
    fail(422, "Open company settings again to load the current draft.");
  const c = b.company,
    next = structuredClone(config);
  next.company = {
    ...next.company,
    name: c.name,
    address: c.address,
    signatory: c.signatory || next.company.signatory,
  };
  next.fields = c.fields.map((f) => ({
    ...f,
    type: ["number", "boolean"].includes(f.type) ? f.type : "string",
    format: ["date", "email"].includes(f.type) ? f.type : undefined,
  }));
  next.documents = c.documents;
  next.workflows.onboarding = { ...next.workflows.onboarding, steps: c.steps };
  next.views = c.views;
  validateConfig(next);
  if (b.company_md !== md(c))
    fail(
      422,
      "The authoring text has changes that need to be applied through the guided settings cards before publishing.",
    );
  if (b.rules_md?.trim() || b.rules?.length)
    fail(
      422,
      "Existing database permissions are preserved. Permission edits require a supported policy update; they cannot be silently overwritten.",
    );
  return next;
}
export async function legacyUi({
  path,
  method,
  url,
  engine,
  actor,
  store,
  readBody,
}) {
  if (path === "/api/agent/schema") {
    const c = await engine.catalog(actor),
      ops = [...c.operations],
      actions = ops.map((o) => o.id);
    if (
      actions.some(
        (a) =>
          a.startsWith("onboarding.") &&
          [
            "onboarding.onboard",
            "onboarding.reopen",
            "onboarding.offboard",
          ].includes(a),
      )
    )
      actions.push("onboarding.review");
    if (
      actions.some((a) =>
        [
          "offer.send",
          "offer.verify",
          "offer.withdraw",
          "offer.reject",
          "offer.expire",
        ].includes(a),
      )
    )
      actions.push("offer.transition");
    return {
      company_name: c.company.name,
      fields: uiCompany((await engine.config(actor)).config).fields,
      views: c.views,
      actions,
      action_specs: ops,
      can_configure: actions.includes("configuration.publish"),
      can_export_master:
        blueprint.entities.employees.read[actor.role] === "tenant",
    };
  }
  if (path === "/api/agent/query" && method === "POST") {
    const b = await readBody();
    return await tool(engine, actor, "query_records", {
      entity: b.entity,
      where: b.where || {},
      limit: b.limit || 1000,
    });
  }
  if (path === "/api/actions/propose" && method === "POST") {
    const b = await readBody(),
      steps = [];
    for (const step of b.steps || []) {
      let operation = step.action,
        input = { ...step.arguments };
      if (operation === "onboarding.review") {
        operation = {
          onboard: "onboarding.onboard",
          reopen: "onboarding.reopen",
          offboard: "onboarding.offboard",
        }[input.decision];
        delete input.decision;
      }
      if (operation === "offer.transition") {
        operation = {
          sent: "offer.send",
          hr_verified: "offer.verify",
          rejected: "offer.reject",
          withdrawn: "offer.withdraw",
          expired: "offer.expire",
        }[input.action];
        input.version = input.revision;
        delete input.revision;
        delete input.action;
        if (operation === "offer.send" && input.manual)
          operation = "offer.mark_sent";
        if (!["offer.send", "offer.mark_sent"].includes(operation))
          delete input.legal_review_confirmed;
        delete input.manual;
      }
      if (
        operation === "document.correct" &&
        String(input.id).startsWith("employees:")
      ) {
        for (const [kind, fields] of Object.entries(input.fields || {})) {
          const docs = await engine.query(
              actor,
              "evidence",
              { employee_id: input.id, kind },
              1000,
            ),
            d = docs.sort(
              (a, b) =>
                (b.uploaded_at || "").localeCompare(a.uploaded_at || "") ||
                (b.source_sequence || 0) - (a.source_sequence || 0),
            )[0];
          if (!d) fail(404, "Document unavailable.");
          steps.push({
            operation,
            input: { id: d.id, version: d.version, fields },
          });
        }
        continue;
      }
      if (operation === "document.name_review" && input.document_type) {
        const docs = await engine.query(
            actor,
            "evidence",
            { employee_id: input.id, kind: input.document_type },
            1000,
          ),
          d = docs.at(-1);
        if (!d) fail(404, "Document unavailable.");
        input = {
          id: d.id,
          version: d.version,
          accepted: input.decision === "accepted",
          reason: input.reason,
        };
      }
      if (!operation) fail(422, "Unsupported action.");
      steps.push({ operation, input });
    }
    if (!steps.length) fail(422, "Choose at least one change.");
    const p =
      steps.length === 1
        ? await engine.propose(actor, steps[0].operation, steps[0].input)
        : await engine.propose(actor, "plan.execute", { steps });
    return oldCard(p.ui);
  }
  let m = /^\/api\/agent\/records\/(.+)\/onboarding$/.exec(path);
  if (m) {
    let key = m[1];
    if (key === "me") {
      key = (await engine.query(actor, "employees", { owner: actor.id }, 1))[0]
        ?.id;
      if (!key) fail(404, "Employee record unavailable.");
    }
    const r = await engine.read(actor, "employees", key),
      safe = await store.redactRecord(actor, r),
      docs = await engine.query(actor, "evidence", { employee_id: key }, 1000),
      fields = {},
      documents = [];
    for (const d of docs) {
      const v = await store.redactRecord(actor, d);
      fields[d.kind] = v.fields;
      documents.push({
        id: d.id,
        kind: d.kind,
        status: d.usable ? "partial" : "unsupported",
        fields: v.fields,
      });
    }
    const config = (await engine.config(actor)).config;
    return {
      ...safe,
      values: safe,
      fields,
      documents,
      name_checks: [],
      checklist: {
        requirements: config.documents.map((g) => ({
          ...g,
          label: g.label || g.id,
          missing_count: Math.max(
            0,
            g.minimum -
              new Set(
                docs
                  .filter((d) => g.types.includes(d.kind) && d.usable)
                  .map((d) => d.kind),
              ).size,
          ),
        })),
      },
      requirements: config.documents.map((g) => ({
        ...g,
        label: g.label || g.id,
        count: docs.filter((d) => g.types.includes(d.kind) && d.usable).length,
      })),
      steps: config.workflows.onboarding?.steps || [],
    };
  }
  m = /^\/api\/agent\/offers(?:\/employee\/(.+))?$/.exec(path);
  if (m) {
    const rows = await engine.query(
      actor,
      "offers",
      m[1] ? { employee_id: m[1] } : {},
      1000,
    );
    return rows.map((r) => ({
      ...r,
      revision: r.version,
      letter_version: r.version,
      valid_until: r.terms.valid_until,
    }));
  }
  if (path.startsWith("/api/agent/views/open/")) {
    const id = path.split("/").at(-1),
      v = (await engine.config(actor)).config.views.find((v) => v.id === id);
    if (!v) fail(404, "View unavailable.");
    return { type: "catalog_sheet", id, title: v.label };
  }
  m = /^\/api\/agent\/views\/([^/]+)$/.exec(path);
  if (m) {
    const v = (await engine.config(actor)).config.views.find(
      (v) => v.id === m[1],
    );
    if (!v) fail(404, "View unavailable.");
    const rows = (
      await tool(engine, actor, "query_records", {
        entity: v.entity,
        limit: 1000,
      })
    ).rows;
    const offset = Number(url.searchParams.get("offset") || 0);
    return {
      columns: v.columns.map((key) => ({ key, label: human(key) })),
      rows: rows.slice(offset, offset + 100),
      count: rows.slice(offset, offset + 100).length,
    };
  }
  if (path.startsWith("/api/config-studio")) {
    const catalog = await engine.catalog(actor);
    if (!catalog.operations.some((o) => o.id === "configuration.publish"))
      fail(403, "Company settings unavailable.");
    const current = await engine.config(actor),
      company = uiCompany(current.config);
    if (path === "/api/config-studio")
      return {
        company,
        company_md: md(company),
        rules: [],
        rules_md: "",
        simple_company: company,
        version: current.revision,
      };
    if (path === "/api/config-studio/versions")
      return (
        await store.all(
          "SELECT id,revision,created FROM config_history WHERE tenant=? ORDER BY revision DESC",
          actor.tenant,
        )
      ).map((r) => ({ ...r, version: r.revision }));
    if (
      path === "/api/config-studio/preview" ||
      path === "/api/config-studio/propose"
    ) {
      const b = await readBody();
      if (b.expected_version !== current.revision)
        fail(409, "Settings changed. Reopen the current settings.");
      const next = settingsFromDraft(current.config, b);
      if (path.endsWith("/preview"))
        return {
          compiled: {
            company: uiCompany(next),
            rules: [],
            questions: [],
            notices: [],
          },
          errors: [],
          impact: {
            added: next.fields.filter(
              (f) => !current.config.fields.some((o) => o.key === f.key),
            ),
            removed: current.config.fields
              .filter(
                (f) =>
                  !f.archived &&
                  next.fields.find((n) => n.key === f.key)?.archived,
              )
              .map((f) => ({ ...f, affected_count: 0 })),
            renamed: next.fields
              .filter(
                (f) =>
                  current.config.fields.find((o) => o.key === f.key)?.label !==
                  f.label,
              )
              .map((f) => ({
                id: f.key,
                before: current.config.fields.find((o) => o.key === f.key)
                  ?.label,
                after: f.label,
              })),
          },
        };
      return oldCard(
        (
          await engine.propose(actor, "configuration.publish", {
            config: next,
            expected_revision: current.revision,
          })
        ).ui,
      );
    }
    if (path.includes("/undo/")) {
      const saved = await store.one(
        "SELECT * FROM config_history WHERE tenant=? AND revision=?",
        actor.tenant,
        Number(path.split("/").at(-1)),
      );
      if (!saved) fail(404, "Settings version unavailable.");
      return oldCard(
        (
          await engine.propose(actor, "configuration.restore", {
            history_id: saved.id,
            expected_revision: current.revision,
          })
        ).ui,
      );
    }
  }
  return undefined;
}
