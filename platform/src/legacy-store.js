// Map existing database tables to the runtime storage contract.
// Existing-table adapter. Native business rows remain authoritative; no row migration.
import { readFileSync } from "node:fs";
import { createHash, randomUUID } from "node:crypto";
import { fail } from "./store.js";
import {
  policyLayout,
  decodePolicy,
  resourceAliases,
  permitsWithDenials,
} from "./legacy-policy.js";
const defaults = JSON.parse(
  readFileSync(new URL("../../config/company.json", import.meta.url), "utf8"),
);
const bindings = JSON.parse(
  readFileSync(
    new URL("../../config/legacy-bindings.json", import.meta.url),
    "utf8",
  ),
);
const q = (s) => '"' + String(s).replaceAll('"', '""') + '"';
const lit = (s) => "'" + String(s).replaceAll("'", "''") + "'";
const parse = (v, fallback = {}) => {
  if (v === null || v === undefined || v === "") return fallback;
  if (typeof v === "object") return v;
  return JSON.parse(v);
};
const hash = (b) => createHash("sha256").update(Buffer.from(b)).digest("hex");
const prefix = "aido_agent_";
const metaFields = new Set([
  "name",
  "email",
  "phone",
  "client",
  "track",
  "status",
  "employment_status",
  "status_reason",
  "verification",
  "last_maker",
]);
export class LegacyAdapter {
  constructor(store, columns, roles) {
    this.store = store;
    this.columns = columns;
    this.roles = roles;
    this.pg = !!store.pool;
    this.nativeEntities = new Map(
      [
        ["employees", "employees"],
        ["evidence", "documents"],
        ["offers", "offer_letters"],
        ["requests", "employee_requests"],
        ["workflows", "workflow_instances"],
      ].filter(([, t]) => columns.has(t)),
    );
  }
  static async inspect(store) {
    const rows = store.pool
      ? await store.rawAll(
          "SELECT table_name,column_name,data_type,is_nullable,column_default FROM information_schema.columns WHERE table_schema='public'",
        )
      : [];
    const columns = new Map();
    if (store.pool) {
      for (const r of rows) {
        if (!columns.has(r.table_name)) columns.set(r.table_name, new Map());
        columns.get(r.table_name).set(r.column_name, r);
      }
    } else
      for (const t of await store.rawAll(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'",
      )) {
        const fields = await store.rawAll(
          "PRAGMA table_info(" + q(t.name) + ")",
        );
        columns.set(t.name, new Map(fields.map((f) => [f.name, f])));
      }
    for (const [t, required] of Object.entries({
      users: ["id", "name", "email", "role", "password"],
      employees: [
        "id",
        "user_id",
        "created_by",
        "name",
        "email",
        "phone",
        "status",
        "version",
        "fields",
        "verification",
      ],
    }))
      for (const key of required)
        if (!columns.get(t)?.has(key))
          fail(
            500,
            `Existing-database preflight: ${t}.${key} is missing. No business tables were changed.`,
          );
    if (policyLayout(columns.get("policy_rules")) === "unsupported")
      fail(
        500,
        "Unsupported policy_rules columns: " +
          [...columns.get("policy_rules").keys()].join(", ") +
          ". Expected compiled spec or legacy scope/effect/conditions_json. No source tables were changed.",
      );
    for (const [table, keys] of Object.entries({
      documents: ["id", "employee_id", "kind", "classification", "extraction"],
      document_uploads: ["doc_id", "content"],
      offer_letters: [
        "id",
        "tenant_id",
        "employee_id",
        "letter_version",
        "revision",
        "status",
        "delivery",
        "reference",
        "terms",
        "created_at",
        "updated_at",
        "valid_until",
        "created_by",
      ],
      offer_files: [
        "id",
        "offer_id",
        "category",
        "content",
        "mime",
        "filename",
        "size",
        "sha256",
        "uploader",
        "created_at",
      ],
      employee_requests: [
        "id",
        "tenant_id",
        "employee_id",
        "user_id",
        "message",
        "fields",
        "before_values",
        "status",
        "version",
        "created",
        "reviewed_by",
        "note",
        "reviewed",
      ],
      workflow_instances: [
        "tenant_id",
        "id",
        "workflow_id",
        "record_id",
        "state",
        "version",
      ],
      workflow_tasks: [
        "tenant_id",
        "id",
        "instance_id",
        "owner",
        "state",
        "due",
        "spec",
      ],
      meta_records: [
        "tenant_id",
        "entity",
        "id",
        "data",
        "version",
        "archived",
      ],
    }))
      if (columns.has(table))
        for (const key of keys)
          if (!columns.get(table).has(key))
            fail(
              500,
              `Unsupported existing ${table}.${key}; source tables were not changed.`,
            );
    let constraints = "";
    if (store.pool)
      constraints = (
        await store.rawAll(
          "SELECT pg_get_constraintdef(c.oid) definition FROM pg_constraint c JOIN pg_class t ON t.oid=c.conrelid JOIN pg_namespace n ON n.oid=t.relnamespace WHERE t.relname='users' AND n.nspname='public' AND c.contype='c'",
        )
      )
        .map((r) => r.definition)
        .filter((s) => /\brole\b/i.test(s))
        .join(" ");
    else
      constraints =
        (
          await store.rawAll(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='users'",
          )
        )[0]?.sql || "";
    const literalRoles =
      /\brole\s+IN\s*\(([^)]+)\)/i.exec(constraints)?.[1] ||
      (/\brole\b.*\bANY\b/i.test(constraints) ? constraints : "");
    const roles = literalRoles
      ? [...literalRoles.matchAll(/'([^']+)'/g)].map((m) => m[1])
      : null;
    return new LegacyAdapter(store, columns, roles);
  }
  has(table, key) {
    return this.columns.get(table)?.has(key) || false;
  }
  col(table, alias, key, fallback = "NULL") {
    return this.has(table, key) ? `${alias}.${q(key)}` : fallback;
  }
  extract(value, key, fallback = "NULL") {
    const expr = this.pg
      ? `(${value})::jsonb ->> ${lit(key)}`
      : `json_extract(${value}, ${lit("$." + key)})`;
    return fallback === "NULL" ? expr : `COALESCE(${expr},${fallback})`;
  }
  json(value, fallback = "{}") {
    return this.pg
      ? `COALESCE(NULLIF(${value},''),${lit(fallback)})::jsonb`
      : `json(COALESCE(NULLIF(${value},''),${lit(fallback)}))`;
  }
  obj(values) {
    return (
      (this.pg ? "jsonb_build_object(" : "json_object(") +
      Object.entries(values)
        .flatMap(([k, v]) => [lit(k), v])
        .join(",") +
      ")"
    );
  }
  merge(...values) {
    return this.pg
      ? "(" + values.join(" || ") + ")::text"
      : values.reduce((a, b) => `json_patch(${a},${b})`);
  }
  bool(condition) {
    return this.pg
      ? `(${condition})`
      : `json(CASE WHEN ${condition} THEN 'true' ELSE 'false' END)`;
  }
  ident(entity, key) {
    return lit(entity + ":") + " || " + key;
  }
  decode(entity, key) {
    const start = entity + ":";
    if (typeof key !== "string" || !key.startsWith(start))
      fail(422, "Use the record reference returned by the current workspace.");
    return key.slice(start.length);
  }
  recordId(entity, key) {
    return entity + ":" + key;
  }
  tenant(alias, table, fallback = "'default'") {
    return this.col(table, alias, "tenant_id", fallback);
  }
  owner(e = "e") {
    const tid = this.tenant(e, "employees");
    return `COALESCE(${e}.user_id,(SELECT u.id FROM ${q("users")} u WHERE lower(u.email)=lower(${e}.email) AND ${this.tenant("u", "users")}=${tid} LIMIT 1))`;
  }
  asText(expr) {
    return this.pg ? `(${expr})::text` : expr;
  }
  async policyDiagnostics() {
    const layout = policyLayout(this.columns.get("policy_rules"));
    const rows = layout
      ? await this.store.rawAll("SELECT * FROM policy_rules")
      : [];
    return {
      layout: layout || "absent",
      columns: [...(this.columns.get("policy_rules")?.keys() || [])],
      rule_count: rows.length,
      blocked_untranslated_rules: rows.filter(
        (row) => decodePolicy(row, layout)._unsupported,
      ).length,
    };
  }
  async initialize(definitions) {
    // Add support state only. Never ALTER, DROP, rename, truncate or copy native tables.
    const ddl = [];
    for (const text of definitions) {
      if (/^CREATE TABLE/.test(text)) {
        const name = /EXISTS (\w+)/.exec(text)[1];
        if (["users", "tenants", "records", "blobs"].includes(name)) continue;
        ddl.push(
          text
            .replace(" BLOB ", " BYTEA ")
            .replace(new RegExp("\\b" + name + "\\b", "g"), prefix + name),
        );
      }
    }
    ddl.push(
      "CREATE TABLE IF NOT EXISTS aido_agent_user_meta(id TEXT PRIMARY KEY,tenant TEXT,version INTEGER NOT NULL DEFAULT 1,must_change INTEGER NOT NULL DEFAULT 0,disabled INTEGER NOT NULL DEFAULT 0,google_sub TEXT)",
      "CREATE TABLE IF NOT EXISTS aido_agent_company_settings(id TEXT PRIMARY KEY,name TEXT NOT NULL,config TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 1)",
      "CREATE TABLE IF NOT EXISTS aido_agent_record_meta(entity TEXT NOT NULL,id TEXT NOT NULL,version INTEGER NOT NULL DEFAULT 1,archived INTEGER NOT NULL DEFAULT 0,extra TEXT NOT NULL,PRIMARY KEY(entity,id))",
      "CREATE TABLE IF NOT EXISTS aido_agent_staged_blobs(id TEXT PRIMARY KEY,tenant TEXT NOT NULL,actor TEXT NOT NULL,owner TEXT,filename TEXT NOT NULL,mime TEXT NOT NULL,bytes BYTEA NOT NULL,sha TEXT NOT NULL,text TEXT NOT NULL,created BIGINT NOT NULL)",
      "CREATE TABLE IF NOT EXISTS aido_agent_extensions(tenant_id TEXT NOT NULL,entity TEXT NOT NULL,id TEXT NOT NULL,data TEXT NOT NULL,version INTEGER NOT NULL DEFAULT 1,archived INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(tenant_id,entity,id))",
    );
    for (const sql of ddl) await this.store.rawRun(sql);
    const tenants = this.columns.has("tenants")
      ? await this.store.rawAll("SELECT * FROM tenants")
      : [];
    if (!tenants.length) {
      for (const row of await this.store.rawAll(
        `SELECT DISTINCT ${this.tenant("u", "users")} id FROM users u`,
      ))
        tenants.push({ id: row.id, name: "Existing company", config: "{}" });
    }
    for (const tenant of tenants) {
      if (
        await this.store.rawOne(
          "SELECT id FROM aido_agent_company_settings WHERE id=?",
          tenant.id,
        )
      )
        continue;
      const config = await this.companyConfig(tenant);
      await this.store.rawRun(
        "INSERT INTO aido_agent_company_settings VALUES(?,?,?,1)",
        tenant.id,
        config.company.name,
        JSON.stringify(config),
      );
    }
    await this.createViews();
  }
  async companyConfig(tenant) {
    const config = structuredClone(defaults);
    let native = parse(tenant.config);
    let company;
    if (this.has("config_versions", "compiled")) {
      const published = await this.store.rawOne(
        "SELECT compiled FROM config_versions WHERE tenant_id=? ORDER BY version DESC LIMIT 1",
        tenant.id,
      );
      company = published && parse(published.compiled).company;
    }
    if (!company && this.has("company_config_md_versions", "configuration")) {
      const row = await this.store.rawOne(
        "SELECT configuration FROM company_config_md_versions WHERE tenant_id=? ORDER BY version DESC LIMIT 1",
        tenant.id,
      );
      if (row) native = { ...native, ...parse(row.configuration) };
    }
    config.company = {
      ...config.company,
      name: company?.name || tenant.name || "Existing company",
      address: company?.address || native.address || "",
      signatory: company?.signatory || native.signatory || "",
    };
    const fields = company?.fields || native.fields;
    if (Array.isArray(fields) && fields.length)
      config.fields = fields.map((f) => ({
        ...f,
        type:
          f.type === "number"
            ? "number"
            : f.type === "boolean"
              ? "boolean"
              : "string",
        format:
          f.format || (["date", "email"].includes(f.type) ? f.type : undefined),
        required: !!f.required,
        archived: !!f.archived,
      }));
    if (Array.isArray(company?.documents)) config.documents = company.documents;
    else if (native.government_types || native.bank_types)
      config.documents = [
        {
          id: "government",
          minimum: native.government_minimum ?? 2,
          types: native.government_types || ["PAN_CARD", "AADHAAR_CARD"],
        },
        {
          id: "bank",
          minimum: native.bank_minimum ?? 1,
          types: native.bank_types || ["BANK_PASSBOOK", "CHEQUE"],
        },
      ];
    if (Array.isArray(company?.views)) config.views = company.views;
    if (Array.isArray(company?.steps) && company.steps.length)
      config.workflows.onboarding = { steps: company.steps };
    return config;
  }
  async view(name, select) {
    if (this.pg)
      await this.store.rawRun(
        `CREATE OR REPLACE VIEW ${q(prefix + name)} AS ${select}`,
      );
    else {
      await this.store.rawRun("DROP VIEW IF EXISTS " + q(prefix + name));
      await this.store.rawRun(`CREATE VIEW ${q(prefix + name)} AS ${select}`);
    }
  }
  async createViews() {
    const tenant = this.col(
      "users",
      "u",
      "tenant_id",
      "COALESCE(m.tenant,'default')",
    );
    const google = this.has("users", "google_sub")
      ? "u.google_sub"
      : this.columns.has("user_identities")
        ? "(SELECT subject FROM user_identities WHERE user_id=u.id AND provider='google' LIMIT 1)"
        : "NULL";
    await this.view(
      "users",
      `SELECT u.id,${tenant} tenant,u.email,u.name,u.role,u.password,${this.col("users", "u", "must_change", "COALESCE(m.must_change,0)")} must_change,${this.col("users", "u", "disabled", "COALESCE(m.disabled,0)")} disabled,${this.col("users", "u", "account_version", this.col("users", "u", "version", "COALESCE(m.version,1)"))} version,COALESCE(${google},m.google_sub) google_sub FROM users u LEFT JOIN aido_agent_user_meta m ON m.id=u.id`,
    );
    await this.view(
      "tenants",
      "SELECT id,name,config,revision FROM aido_agent_company_settings",
    );
    const extra = this.json("COALESCE(m.extra,'{}')");
    const eData = this.merge(
      this.json(this.col("employees", "e", "metadata", "'{}'")),
      extra,
      this.obj({
        name: "e.name",
        email: "e.email",
        phone: "e.phone",
        client: this.col("employees", "e", "client", "''"),
        track: this.col("employees", "e", "track", "''"),
        status: "e.status",
        employment_status: this.col(
          "employees",
          "e",
          "employment_status",
          this.extract(extra, "employment_status", "'inactive'"),
        ),
        status_reason: `COALESCE(${this.col("employees", "e", "status_reason", this.extract(extra, "status_reason"))},'')`,
        verification: this.json("e.verification"),
        last_maker: this.extract(extra, "last_maker", "e.created_by"),
      }),
    );
    const queries = [
      `SELECT ${this.ident("employees", "e.id")} id,${this.tenant("e", "employees")} tenant,'employees' entity,${this.owner()} owner,${eData} data,e.version version,CASE WHEN ${this.col("employees", "e", "deleted_at")} IS NULL THEN 0 ELSE 1 END archived FROM employees e LEFT JOIN aido_agent_record_meta m ON m.entity='employees' AND m.id=e.id`,
    ];
    if (this.nativeEntities.has("evidence")) {
      const extract = this.json("d.extraction");
      const rawFields = this.pg
        ? `COALESCE(${extract}->'extracted_data','{}'::jsonb)`
        : `json(COALESCE(json_extract(d.extraction,'$.extracted_data'),'{}'))`;
      const lastId = `(SELECT dd.id FROM documents dd WHERE dd.employee_id=d.employee_id AND dd.kind=d.kind ORDER BY ${this.has("documents", "position") ? "dd.position" : this.pg ? "dd.id" : "dd.rowid"} DESC LIMIT 1)`;
      const currentFields = this.pg
        ? `COALESCE(${this.json("e.fields")}->d.kind,${rawFields})`
        : `json(COALESCE(json_extract(e.fields,'$.' || d.kind),${rawFields}))`;
      const fields = `CASE WHEN d.id=${lastId} THEN ${currentFields} ELSE ${rawFields} END`;
      const fieldsJson = this.pg ? `(${fields})::jsonb` : `json(${fields})`;
      const withName = this.merge(
        fieldsJson,
        this.obj({
          name: `COALESCE(${this.extract(fieldsJson, "name")},${this.extract(fieldsJson, "account_holder_name")})`,
        }),
      );
      const dData = this.merge(
        extra,
        this.obj({
          employee_id: this.ident("employees", "e.id"),
          kind: "d.kind",
          blob_id: this.extract(extra, "blob_id", "'doc:' || d.id"),
          sha: this.extract(
            this.json("d.classification"),
            "sha256",
            "'legacy:' || d.id",
          ),
          fields: this.pg ? `(${withName})::jsonb` : `json(${withName})`,
          usable: this.bool(
            `COALESCE(${this.extract(extract, "is_mock", "'false'")},'false') NOT IN ('true','1') AND ${this.extract(extract, "status", "''")} IN ('success','partial')`,
          ),
          name_review: this.pg
            ? `COALESCE(${extra}->'name_review','{}'::jsonb)`
            : `json(COALESCE(json_extract(m.extra,'$.name_review'),'{}'))`,
          uploaded_at: this.extract(extra, "uploaded_at"),
          source_sequence: this.has("documents", "position")
            ? "d.position"
            : this.pg
              ? "0"
              : "d.rowid",
        }),
      );
      queries.push(
        `SELECT ${this.ident("evidence", "d.id")} id,${this.tenant("e", "employees")} tenant,'evidence' entity,${this.owner()} owner,${dData} data,COALESCE(m.version,1) version,COALESCE(m.archived,0) archived FROM documents d JOIN employees e ON e.id=d.employee_id LEFT JOIN aido_agent_record_meta m ON m.entity='evidence' AND m.id=d.id`,
      );
    }
    if (this.nativeEntities.has("offers")) {
      const files = this.columns.has("offer_files")
        ? this.pg
          ? `COALESCE((SELECT jsonb_agg(jsonb_build_object('id',f.id,'filename',f.filename,'mime',f.mime)) FROM offer_files f WHERE f.offer_id=o.id AND f.category<>'signed'),'[]'::jsonb)`
          : `json(COALESCE((SELECT json_group_array(json_object('id',f.id,'filename',f.filename,'mime',f.mime)) FROM offer_files f WHERE f.offer_id=o.id AND f.category<>'signed'),'[]'))`
        : this.pg
          ? "'[]'::jsonb"
          : "json('[]')";
      const signed = this.columns.has("offer_files")
        ? "(SELECT f.id FROM offer_files f WHERE f.offer_id=o.id AND f.category='signed' ORDER BY f.created_at DESC LIMIT 1)"
        : this.extract(extra, "signed_blob");
      const terms = this.merge(
        this.json("o.terms"),
        this.obj({ valid_until: "o.valid_until" }),
      );
      const dData = this.merge(
        extra,
        this.obj({
          employee_id: this.ident("employees", "e.id"),
          employee_name: "e.name",
          terms: this.pg ? `(${terms})::jsonb` : `json(${terms})`,
          status: "o.status",
          delivery: "o.delivery",
          files,
          signed_blob: signed,
        }),
      );
      queries.push(
        `SELECT ${this.ident("offers", "o.id")} id,o.tenant_id tenant,'offers' entity,${this.owner()} owner,${dData} data,o.revision version,COALESCE(m.archived,0) archived FROM offer_letters o JOIN employees e ON e.id=o.employee_id LEFT JOIN aido_agent_record_meta m ON m.entity='offers' AND m.id=o.id`,
      );
    }
    if (this.nativeEntities.has("requests")) {
      const stale = this.pg
        ? `NOT ((${eData})::jsonb @> ${this.json("r.before_values")})`
        : `EXISTS (SELECT 1 FROM json_each(r.before_values) bf WHERE bf.value IS NOT json_extract(${eData}, '$.' || bf.key))`;
      const dData = this.merge(
        extra,
        this.obj({
          employee_id: this.ident("employees", "e.id"),
          subject_version: this.pg
            ? `COALESCE((${this.extract(extra, "subject_version")})::integer,CASE WHEN ${stale} THEN -1 ELSE e.version END)`
            : this.extract(
                extra,
                "subject_version",
                `CASE WHEN ${stale} THEN -1 ELSE e.version END`,
              ),
          message: "r.message",
          changes: this.json("r.fields"),
          status: "r.status",
          note: "COALESCE(r.note,'')",
        }),
      );
      queries.push(
        `SELECT ${this.ident("requests", "r.id")} id,r.tenant_id tenant,'requests' entity,r.user_id owner,${dData} data,r.version version,COALESCE(m.archived,0) archived FROM employee_requests r JOIN employees e ON e.id=r.employee_id LEFT JOIN aido_agent_record_meta m ON m.entity='requests' AND m.id=r.id`,
      );
    }
    if (this.nativeEntities.has("workflows")) {
      const tasks = this.columns.has("workflow_tasks")
        ? this.pg
          ? `COALESCE((SELECT jsonb_agg(jsonb_build_object('step',COALESCE(t.spec::jsonb->>'id',w.state),'owner',t.owner,'status',t.state,'due',t.due)) FROM workflow_tasks t WHERE t.instance_id=w.id AND t.tenant_id=w.tenant_id),'[]'::jsonb)`
          : `json(COALESCE((SELECT json_group_array(json_object('step',COALESCE(json_extract(t.spec,'$.id'),w.state),'owner',t.owner,'status',t.state,'due',t.due)) FROM workflow_tasks t WHERE t.instance_id=w.id AND t.tenant_id=w.tenant_id),'[]'))`
        : this.pg
          ? "'[]'::jsonb"
          : "json('[]')";
      const dData = this.merge(
        extra,
        this.obj({
          employee_id: this.ident("employees", "e.id"),
          definition: "w.workflow_id",
          state: "w.state",
          tasks,
        }),
      );
      queries.push(
        `SELECT ${this.ident("workflows", "w.id")} id,w.tenant_id tenant,'workflows' entity,${this.owner()} owner,${dData} data,w.version version,COALESCE(m.archived,0) archived FROM workflow_instances w JOIN employees e ON e.id=w.record_id LEFT JOIN aido_agent_record_meta m ON m.entity='workflows' AND m.id=w.id`,
      );
    }
    this.extensionTable = this.columns.has("meta_records")
      ? "meta_records"
      : "aido_agent_extensions";
    queries.push(
      `SELECT x.entity || ':' || x.id id,x.tenant_id tenant,x.entity,${this.extract("mm.extra", "owner")} owner,x.data,x.version,x.archived FROM ${q(this.extensionTable)} x LEFT JOIN aido_agent_record_meta mm ON mm.entity=x.entity AND mm.id=x.id WHERE x.entity NOT IN (${[...this.nativeEntities.keys()].map(lit).join(",")})`,
    );
    await this.view("records", queries.join(" UNION ALL "));
    const bQueries = [
      "SELECT id,tenant,actor,owner,filename,mime,bytes,sha,text,created FROM aido_agent_staged_blobs",
    ];
    if (this.columns.has("documents") && this.columns.has("document_uploads"))
      bQueries.push(
        `SELECT ${this.extract(extra, "blob_id", "'doc:' || d.id")} id,${this.tenant("e", "employees")} tenant,${this.extract(extra, "uploader", "e.created_by")} actor,${this.owner()} owner,${this.extract(extra, "filename", "'document-' || d.id")} filename,${this.extract(extra, "mime", "'application/octet-stream'")} mime,u.content bytes,${this.extract(this.json("d.classification"), "sha256", "'legacy:' || d.id")} sha,${this.extract(this.json("d.extraction"), "ocr_text", "''")} text,0 created FROM documents d JOIN employees e ON e.id=d.employee_id JOIN document_uploads u ON u.doc_id=d.id LEFT JOIN aido_agent_record_meta m ON m.entity='evidence' AND m.id=d.id`,
      );
    if (this.columns.has("offer_files"))
      bQueries.push(
        `SELECT f.id,o.tenant_id tenant,f.uploader actor,${this.owner()} owner,f.filename,f.mime,f.content bytes,f.sha256 sha,'' text,CAST(f.created_at*1000 AS BIGINT) created FROM offer_files f JOIN offer_letters o ON o.id=f.offer_id JOIN employees e ON e.id=o.employee_id`,
      );
    await this.view("blobs", bQueries.join(" UNION ALL "));
  }
  rewrite(sql) {
    const names = new Set([
      "users",
      "tenants",
      "records",
      "blobs",
      "sessions",
      "attempts",
      "proposals",
      "threads",
      "messages",
      "audit",
      "jobs",
      "runs",
      "config_history",
      "context_outbox",
      "legacy_archive",
      "invites",
      "claims",
      "oauth",
    ]);
    return sql
      .replace(/\b(\w+)(?=\.)/g, (full, name) =>
        names.has(name) ? q(prefix + name) : full,
      )
      .replace(/\b(FROM|JOIN|INTO|UPDATE)\s+(\w+)/gi, (full, op, name) =>
        names.has(name) ? `${op} ${q(prefix + name)}` : full,
      );
  }
  async writeNative(table, values, io, where = null) {
    const filtered = Object.fromEntries(
      Object.entries(values).filter(
        ([k, v]) => this.has(table, k) && v !== undefined,
      ),
    );
    const keys = Object.keys(filtered);
    if (!keys.length) fail(500, "No supported native fields.");
    if (where) {
      const tests = Object.keys(where);
      return io.run(
        `UPDATE ${q(table)} SET ${keys.map((k) => q(k) + "=?").join(",")} WHERE ${tests.map((k) => q(k) + "=?").join(" AND ")}`,
        [...Object.values(filtered), ...Object.values(where)],
      );
    }
    return io.run(
      `INSERT INTO ${q(table)} (${keys.map(q).join(",")}) VALUES (${keys.map(() => "?").join(",")})`,
      Object.values(filtered),
    );
  }
  async setMeta(entity, key, values, io) {
    await io.run(
      "INSERT INTO aido_agent_record_meta(entity,id,version,archived,extra) VALUES(?,?,?,?,?) ON CONFLICT(entity,id) DO UPDATE SET version=excluded.version,archived=excluded.archived,extra=excluded.extra",
      [
        entity,
        key,
        values.version || 1,
        values.archived ? 1 : 0,
        JSON.stringify(values.extra || {}),
      ],
    );
  }
  async writeUser(row, old, io) {
    if (this.roles && !this.roles.includes(row.role))
      fail(
        422,
        "This account role is not supported by the existing database constraint.",
      );
    const values = {
      id: row.id,
      tenant_id: row.tenant,
      email: row.email,
      name: row.name,
      role: row.role,
      password: row.password,
      must_change: row.must_change,
      disabled: row.disabled,
      account_version: row.version,
      version: row.version,
      google_sub: row.google_sub,
    };
    const where = old
      ? {
          id: row.id,
          ...(this.has("users", "account_version")
            ? { account_version: old.version }
            : this.has("users", "version")
              ? { version: old.version }
              : {}),
        }
      : null;
    const n = await this.writeNative("users", values, io, where);
    if (old && n !== 1) fail(409, "Account changed.");
    await io.run(
      "INSERT INTO aido_agent_user_meta VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET tenant=excluded.tenant,version=excluded.version,must_change=excluded.must_change,disabled=excluded.disabled,google_sub=excluded.google_sub",
      [
        row.id,
        row.tenant,
        row.version || 1,
        row.must_change || 0,
        row.disabled || 0,
        row.google_sub || null,
      ],
    );
    if (this.columns.has("user_identities") && row.google_sub)
      await io.run(
        "INSERT INTO user_identities(user_id,provider,subject,email,linked_at) VALUES(?,'google',?,?,?) ON CONFLICT(user_id,provider) DO UPDATE SET subject=excluded.subject,email=excluded.email",
        [row.id, row.google_sub, row.email, Date.now() / 1000],
      );
    if (
      old &&
      Number(row.version) !== Number(old.version) &&
      this.columns.has("auth_sessions")
    )
      await io.run("DELETE FROM auth_sessions WHERE user_id=?", [row.id]);
    if (!old && row.role === "employee" && this.has("employees", "user_id")) {
      const params = [row.id, row.email];
      let where = "user_id IS NULL AND lower(email)=lower(?)";
      if (this.has("employees", "tenant_id")) {
        where += " AND tenant_id=?";
        params.push(row.tenant);
      }
      await io.run("UPDATE employees SET user_id=? WHERE " + where, params);
    }
    return n;
  }
  async writeRecord(record, old, io) {
    const entity = record.entity,
      key = this.decode(entity, record.id),
      data = parse(record.data);
    const table = this.nativeEntities.get(entity);
    const extras = {};
    let values = {};
    if (entity === "employees") {
      const native = old
        ? await io.one("SELECT * FROM employees WHERE id=?", [key])
        : null;
      const metadata = {
        ...parse(native?.metadata),
        ...Object.fromEntries(
          Object.entries(data).filter(([k]) => !metaFields.has(k)),
        ),
      };
      values = {
        id: key,
        user_id: record.owner,
        tenant_id: record.tenant,
        created_by:
          native?.created_by || data.last_maker || io.actor?.id || record.owner,
        name: data.name,
        email: data.email,
        phone: data.phone,
        client: data.client ?? native?.client ?? "",
        track: data.track ?? native?.track ?? "onboard",
        status: data.status,
        fields: native?.fields || "{}",
        verification: JSON.stringify(data.verification || {}),
        version: record.version,
        deleted_at: record.archived
          ? native?.deleted_at || Date.now() / 1000
          : null,
        metadata: JSON.stringify(metadata),
        employment_status: data.employment_status,
        status_reason: data.status_reason || null,
      };
      extras.last_maker = data.last_maker || native?.created_by;
      for (const k of ["employment_status", "status_reason"])
        if (!this.has("employees", k) && data[k] !== undefined)
          extras[k] = data[k];
    } else if (entity === "evidence" && table) {
      const parent = this.decode("employees", data.employee_id);
      const original = old
        ? await io.one("SELECT * FROM documents WHERE id=?", [key])
        : null;
      const extraction = {
        ...parse(original?.extraction),
        document_type: data.kind,
        extracted_data: data.fields,
        status: data.usable ? "partial" : "unsupported",
        is_mock: false,
        extraction_source:
          parse(original?.extraction).extraction_source || "agent_review",
      };
      const classification = {
        ...parse(original?.classification),
        document_type: data.kind,
        sha256: data.sha,
      };
      values = {
        id: key,
        employee_id: parent,
        kind: data.kind,
        classification: JSON.stringify(classification),
        extraction: JSON.stringify(extraction),
      };
      Object.assign(extras, {
        blob_id: data.blob_id,
        name_review: data.name_review || {},
        uploaded_at: data.uploaded_at ?? null,
      });
      io.fileLinks.push({
        entity,
        key,
        blob: data.blob_id,
        parent,
        fields: data.fields,
      });
    } else if (entity === "offers" && table) {
      const parent = this.decode("employees", data.employee_id),
        native = old
          ? await io.one("SELECT * FROM offer_letters WHERE id=?", [key])
          : null;
      const max = old
        ? null
        : await io.one(
            "SELECT MAX(letter_version) n FROM offer_letters WHERE tenant_id=? AND employee_id=?",
            [record.tenant, parent],
          );
      values = {
        id: key,
        tenant_id: record.tenant,
        employee_id: parent,
        letter_version: native?.letter_version || Number(max?.n || 0) + 1,
        revision: record.version,
        status: data.status,
        delivery: data.delivery,
        reference: native?.reference || "AIDO-" + key,
        terms: JSON.stringify(data.terms),
        valid_until: data.terms.valid_until,
        created_at: native?.created_at || Date.now() / 1000,
        updated_at: Date.now() / 1000,
        created_by: native?.created_by || io.actor?.id || record.owner,
      };
      for (const f of data.files || [])
        io.fileLinks.push({ entity, key, blob: f.id, category: "generated" });
      if (data.signed_blob)
        io.fileLinks.push({
          entity,
          key,
          blob: data.signed_blob,
          category: "signed",
        });
    } else if (entity === "requests" && table) {
      const parent = this.decode("employees", data.employee_id),
        person = await io.one("SELECT * FROM employees WHERE id=?", [parent]),
        native = old
          ? await io.one("SELECT * FROM employee_requests WHERE id=?", [key])
          : null;
      values = {
        id: key,
        tenant_id: record.tenant,
        employee_id: parent,
        user_id: record.owner,
        message: data.message,
        fields: JSON.stringify(data.changes || {}),
        before_values:
          native?.before_values ||
          JSON.stringify(
            Object.fromEntries(
              Object.keys(data.changes || {}).map((k) => [k, person?.[k]]),
            ),
          ),
        status: data.status,
        version: record.version,
        created: native?.created || Date.now() / 1000,
        reviewed_by:
          data.status === "pending" ? native?.reviewed_by : io.actor?.id,
        note: data.note || "",
        reviewed:
          data.status === "pending" ? native?.reviewed : Date.now() / 1000,
      };
      extras.subject_version = data.subject_version;
    } else if (entity === "workflows" && table) {
      values = {
        tenant_id: record.tenant,
        id: key,
        workflow_id: data.definition,
        record_id: this.decode("employees", data.employee_id),
        state: data.state,
        version: record.version,
      };
      if (this.columns.has("workflow_tasks"))
        io.taskLinks.push({
          key,
          tenant: record.tenant,
          tasks: data.tasks || [],
        });
    } else {
      const mapped = {
        tenant_id: record.tenant,
        entity,
        id: key,
        data: record.data,
        version: record.version,
        archived: record.archived,
      };
      await this.setMeta(
        entity,
        key,
        {
          version: record.version,
          archived: record.archived,
          extra: { owner: record.owner },
        },
        io,
      );
      if (old)
        return io.run(
          `UPDATE ${q(this.extensionTable)} SET data=?,version=?,archived=? WHERE tenant_id=? AND entity=? AND id=? AND version=?`,
          [
            mapped.data,
            mapped.version,
            mapped.archived,
            mapped.tenant_id,
            entity,
            key,
            old.version,
          ],
        );
      return io.run(
        `INSERT INTO ${q(this.extensionTable)} VALUES(?,?,?,?,?,?)`,
        [
          mapped.tenant_id,
          entity,
          key,
          mapped.data,
          mapped.version,
          mapped.archived,
        ],
      );
    }
    const versionColumn = entity === "offers" ? "revision" : "version";
    let where = old
      ? {
          id: key,
          ...(this.has(table, versionColumn)
            ? { [versionColumn]: old.version }
            : {}),
        }
      : null;
    if (entity === "workflows" && where) where.tenant_id = record.tenant;
    const changed = await this.writeNative(table, values, io, where);
    if (old && changed !== 1) fail(409, "Native record version changed.");
    await this.setMeta(
      entity,
      key,
      { version: record.version, archived: record.archived, extra: extras },
      io,
    );
    if (
      entity === "employees" &&
      this.columns.has("org_positions") &&
      Object.hasOwn(data, "manager_id")
    ) {
      await io.run(
        "INSERT INTO org_positions(tenant_id,employee_id,manager_id) VALUES(?,?,?) ON CONFLICT(tenant_id,employee_id) DO UPDATE SET manager_id=excluded.manager_id",
        [
          record.tenant,
          key,
          data.manager_id ? this.decode("employees", data.manager_id) : null,
        ],
      );
    }
    if (entity === "employees") io.auditTargets.add(key);
    return changed;
  }
  parseUpdate(sql, params) {
    const match = /^UPDATE\s+(\w+)\s+SET\s+(.+?)\s+WHERE\s+(.+)$/i.exec(
      sql.trim(),
    );
    if (!match) fail(500, "Unsupported compatibility update.");
    let offset = 0;
    const assignments = match[2].split(",").map((s) => {
      const m = /^(\w+)\s*=\s*(.+)$/.exec(s.trim());
      if (!m) fail(500, "Unsupported assignment.");
      const value = m[2].trim();
      if (value === "?") return { key: m[1], value: params[offset++] };
      if (/^'.*'$/.test(value))
        return { key: m[1], value: value.slice(1, -1).replaceAll("''", "'") };
      if (/^\d+$/.test(value)) return { key: m[1], value: Number(value) };
      const arithmetic = /^(\w+)\s*\+\s*(\d+)$/.exec(value);
      if (arithmetic)
        return { key: m[1], from: arithmetic[1], add: Number(arithmetic[2]) };
      fail(500, "Unsupported compatibility expression.");
    });
    return {
      table: match[1],
      assignments,
      where: match[3],
      params: params.slice(offset),
    };
  }
  async execute(sql, params, io) {
    const update = /^UPDATE\s+(users|tenants|records|blobs)\s+/i.test(
      sql.trim(),
    );
    if (update) {
      const u = this.parseUpdate(sql, params),
        matched = await io.all(
          `SELECT * FROM ${q(prefix + u.table)} WHERE ${u.where}`,
          u.params,
        );
      let count = 0;
      for (const old of matched) {
        const row = { ...old };
        for (const a of u.assignments)
          row[a.key] = a.from ? Number(row[a.from]) + a.add : a.value;
        if (u.table === "users") count += await this.writeUser(row, old, io);
        if (u.table === "tenants") {
          const settings = await io.run(
            "UPDATE aido_agent_company_settings SET name=?,config=?,revision=? WHERE id=? AND revision=?",
            [row.name, row.config, row.revision, row.id, old.revision],
          );
          count += settings;
          if (settings && row.name !== old.name && this.columns.has("tenants"))
            await this.writeNative("tenants", { name: row.name }, io, {
              id: row.id,
            });
        }
        if (u.table === "records")
          count += await this.writeRecord(row, old, io);
        if (u.table === "blobs") {
          const staged = await io.one(
            "SELECT id FROM aido_agent_staged_blobs WHERE id=?",
            [row.id],
          );
          if (staged)
            count += await io.run(
              "UPDATE aido_agent_staged_blobs SET owner=? WHERE id=?",
              [row.owner, row.id],
            );
          else count++;
        }
      }
      return count;
    }
    const insert =
      /^INSERT INTO\s+(users|tenants|records|blobs)(?:\s|\()/i.exec(sql.trim());
    if (insert) {
      const name = insert[1];
      if (name === "users") {
        let row;
        if (/\(id,tenant,email,name,role,password,must_change\)/.test(sql))
          row = {
            id: params[0],
            tenant: params[1],
            email: params[2],
            name: params[3],
            role: params[4],
            password: params[5],
            must_change: 0,
            disabled: 0,
            version: 1,
            google_sub: null,
          };
        else
          row = Object.fromEntries(
            [
              "id",
              "tenant",
              "email",
              "name",
              "role",
              "password",
              "must_change",
              "disabled",
              "version",
              "google_sub",
            ].map((k, i) => [k, params[i]]),
          );
        return this.writeUser(row, null, io);
      }
      if (name === "tenants") {
        const [key, title, config] = params;
        if (this.columns.has("tenants"))
          await this.writeNative(
            "tenants",
            {
              id: key,
              name: title,
              config: JSON.stringify({
                fields: parse(config).fields.map((f) => ({
                  ...f,
                  type: f.type === "string" ? "text" : f.type,
                })),
                government_minimum:
                  parse(config).documents.find((d) => d.id === "government")
                    ?.minimum ?? 0,
                bank_minimum:
                  parse(config).documents.find((d) => d.id === "bank")
                    ?.minimum ?? 0,
                government_types:
                  parse(config).documents.find((d) => d.id === "government")
                    ?.types || [],
                bank_types:
                  parse(config).documents.find((d) => d.id === "bank")?.types ||
                  [],
                stages: ["draft", "submitted", "onboarded"],
              }),
              version: 1,
              created: Date.now() / 1000,
            },
            io,
          );
        return io.run(
          "INSERT INTO aido_agent_company_settings VALUES(?,?,?,1)",
          [key, title, config],
        );
      }
      if (name === "records") {
        io.pending.push(
          Object.fromEntries(
            [
              "id",
              "tenant",
              "entity",
              "owner",
              "data",
              "version",
              "archived",
            ].map((k, i) => [k, params[i]]),
          ),
        );
        return 1;
      }
      if (name === "blobs")
        return io.run(
          "INSERT INTO aido_agent_staged_blobs VALUES(?,?,?,?,?,?,?,?,?,?)",
          params,
        );
    }
    if (/^\s*(SELECT|WITH)\b/i.test(sql))
      return (await io.all(this.rewrite(sql), params)).length;
    return io.run(this.rewrite(sql), params);
  }
  async flush(io) {
    for (const row of io.pending) await this.writeRecord(row, null, io);
    for (const link of io.fileLinks) {
      const staged = await io.one(
        "SELECT * FROM aido_agent_staged_blobs WHERE id=?",
        [link.blob],
      );
      if (link.entity === "evidence") {
        if (staged && this.columns.has("document_uploads")) {
          const duplicate = await io.one(
            "SELECT d.id FROM documents d JOIN document_uploads u ON u.doc_id=d.id WHERE d.employee_id=? AND d.id<>? AND u.content=?",
            [link.parent, link.key, staged.bytes],
          );
          if (duplicate)
            fail(409, "The same file is already attached to this employee.");
          await io.run(
            "INSERT INTO document_uploads(doc_id,content) VALUES(?,?) ON CONFLICT(doc_id) DO UPDATE SET content=excluded.content",
            [link.key, staged.bytes],
          );
          const d = await io.one(
            "SELECT extraction FROM documents WHERE id=?",
            [link.key],
          );
          const extraction = { ...parse(d.extraction), ocr_text: staged.text };
          await this.writeNative(
            "documents",
            { extraction: JSON.stringify(extraction) },
            io,
            { id: link.key },
          );
          const meta = await io.one(
            "SELECT extra FROM aido_agent_record_meta WHERE entity='evidence' AND id=?",
            [link.key],
          );
          const extras = {
            ...parse(meta.extra),
            filename: staged.filename,
            mime: staged.mime,
            uploader: staged.actor,
          };
          await io.run(
            "UPDATE aido_agent_record_meta SET extra=? WHERE entity='evidence' AND id=?",
            [JSON.stringify(extras), link.key],
          );
          await io.run("DELETE FROM aido_agent_staged_blobs WHERE id=?", [
            staged.id,
          ]);
        }
        const person = await io.one("SELECT fields FROM employees WHERE id=?", [
          link.parent,
        ]);
        const doc = await io.one("SELECT kind FROM documents WHERE id=?", [
          link.key,
        ]);
        const fields = { ...parse(person.fields), [doc.kind]: link.fields };
        await this.writeNative(
          "employees",
          { fields: JSON.stringify(fields) },
          io,
          { id: link.parent },
        );
        io.auditTargets.add(link.parent);
      } else if (
        link.entity === "offers" &&
        staged &&
        this.columns.has("offer_files")
      ) {
        await this.writeNative(
          "offer_files",
          {
            id: staged.id,
            offer_id: link.key,
            category: link.category,
            content: staged.bytes,
            mime: staged.mime,
            filename: staged.filename,
            size: staged.bytes.length,
            sha256: hash(staged.bytes),
            uploader: staged.actor,
            created_at: Date.now() / 1000,
          },
          io,
        );
        await io.run("DELETE FROM aido_agent_staged_blobs WHERE id=?", [
          staged.id,
        ]);
      }
    }
    for (const group of io.taskLinks)
      for (const task of group.tasks) {
        const matches = await io.all(
          "SELECT * FROM workflow_tasks WHERE tenant_id=? AND instance_id=?",
          [group.tenant, group.key],
        );
        const saved = matches.find((t) => parse(t.spec).id === task.step);
        const values = {
          tenant_id: group.tenant,
          id: saved?.id || randomUUID(),
          instance_id: group.key,
          owner: task.owner,
          state: task.status,
          due: task.due
            ? Number.isFinite(Number(task.due))
              ? Number(task.due)
              : Date.parse(task.due) / 1000
            : null,
          spec: JSON.stringify({
            ...parse(saved?.spec),
            id: task.step,
            owner: task.owner,
          }),
        };
        await this.writeNative(
          "workflow_tasks",
          values,
          io,
          saved ? { tenant_id: group.tenant, id: saved.id } : null,
        );
      }
    if (this.columns.has("audit") && io.actor)
      for (const key of io.auditTargets)
        await this.writeNative(
          "audit",
          {
            employee_id: key,
            actor: io.actor.id,
            action: "agent_operation",
            details: JSON.stringify({ source: "agentic_runtime" }),
            created: new Date().toISOString(),
          },
          io,
        );
  }
  // A native published permission is an additional restriction, never a grant from model input.
  async grants(actor, resource, action) {
    const layout = policyLayout(this.columns.get("policy_rules"));
    if (!layout) return null;
    const aliases = resourceAliases(resource);
    const rows = await this.store.rawAll(
      `SELECT * FROM policy_rules WHERE tenant_id=? AND role IN (?,?) AND resource IN (${[...aliases, "*"].map(() => "?").join(",")}) AND action IN (?,?)`,
      actor.tenant,
      actor.role,
      "*",
      ...aliases,
      "*",
      action,
      "*",
    );
    const rules = rows.map((row) => decodePolicy(row, layout));
    if (
      rules.some((r) => r.scope === "team") &&
      this.columns.has("org_positions")
    ) {
      const person = await this.store.rawOne(
        "SELECT id FROM employees WHERE tenant_id=? AND user_id=?",
        actor.tenant,
        actor.id,
      );
      const team = person
        ? await this.store.rawAll(
            "WITH RECURSIVE reports(employee_id) AS (SELECT employee_id FROM org_positions WHERE tenant_id=? AND manager_id=? UNION SELECT p.employee_id FROM org_positions p JOIN reports r ON p.manager_id=r.employee_id WHERE p.tenant_id=?) SELECT employee_id FROM reports",
            actor.tenant,
            person.id,
            actor.tenant,
          )
        : [];
      for (const r of rules) r._team = new Set(team.map((t) => t.employee_id));
    } else
      for (const r of rules)
        if (r.scope === "team" && r.effect === "deny") r.scope = "tenant";
    return permitsWithDenials(rules);
  }

  match(rule, actor, target) {
    return (
      this.matchBase(rule, actor, target) &&
      !(rule._denies || []).some((deny) => this.matchBase(deny, actor, target))
    );
  }
  matchBase(rule, actor, target) {
    if (target.tenant !== undefined && target.tenant !== actor.tenant)
      return false;
    if (
      rule.default_self &&
      actor.tenant === "default" &&
      target.id !== actor.id
    )
      return false;
    if (rule.target_roles?.length && !rule.target_roles.includes(target.role))
      return false;
    if (
      rule.protected_target_self &&
      target.role === rule.protected_target_self &&
      target.id !== actor.id
    )
      return false;
    if (
      rule.scope === "self" &&
      target.owner !== actor.id &&
      target.id !== actor.id
    )
      return false;
    if (
      rule.scope === "team" &&
      !rule._team?.has(
        String(target.employee_id || target.id).replace(/^[^:]+:/, ""),
      )
    )
      return false;
    return true;
  }
  async readPolicy(actor, entity) {
    const resource = ["evidence", "offers", "requests", "workflows"].includes(
      entity,
    )
      ? "employees"
      : entity;
    const rules = await this.grants(actor, resource, "read");
    const extra =
      entity === "offers"
        ? await this.grants(actor, "action:offer.read", "execute")
        : entity === "requests"
          ? await this.grants(actor, entity, "read")
          : null;
    if (rules === null) return null;
    if (!rules.length) return () => false;
    return (target) =>
      rules.some((rule) => this.match(rule, actor, target)) &&
      (extra === null || extra.some((rule) => this.match(rule, actor, target)));
  }
  async authorizeOperation(actor, operation, record = null, input = {}) {
    const map = bindings[operation];
    if (!map) return;
    const rules = await this.grants(actor, map[0], map[1]);
    if (rules === null) return;
    const matched = rules.filter((r) =>
      record ? this.match(r, actor, record) : !(r._denies || []).length,
    );
    if (operation === "employee.update")
      for (const field of Object.keys(input.changes || {}))
        if (
          !matched.some(
            (r) =>
              (!r.fields || r.fields.includes(field)) &&
              !(r.hidden_fields || []).includes(field),
          )
        )
          fail(403, "The existing policy does not allow editing this field.");
    if (!matched.length)
      fail(403, "The existing database policy does not allow this operation.");
  }
  async allowedOperation(actor, key, spec) {
    if (
      this.roles &&
      spec.steps.some(
        (s) =>
          s.command === "account.invite" &&
          typeof s.role === "string" &&
          !this.roles.includes(s.role),
      )
    )
      return false;
    try {
      await this.authorizeOperation(actor, key);
      return true;
    } catch {
      return false;
    }
  }
  async redact(actor, record) {
    if (!["employees", "evidence"].includes(record.entity)) return record;
    const rules = await this.grants(actor, "employees", "read");
    if (rules === null) return record;
    const matching = rules.filter((r) => this.match(r, actor, record));
    if (!matching.length) fail(404, "Record unavailable.");
    const pii = matching.some((r) => r.pii);
    const result = { ...record };
    if (record.entity === "evidence" && !pii) result.fields = {};
    if (record.entity === "employees") {
      const company = await this.store.one(
        "SELECT * FROM tenants WHERE id=?",
        actor.tenant,
      );
      for (const f of parse(company.config).fields) {
        if (
          !matching.some(
            (r) =>
              (!r.fields || r.fields.includes(f.key)) &&
              !(r.hidden_fields || []).includes(f.key) &&
              (!f.private || r.pii || (r.fields || []).includes(f.key)),
          )
        )
          delete result[f.key];
      }
      if (!pii) delete result.verification;
    }
    return result;
  }
  async assertFileRead(actor, blob) {
    // Membership is checked by the caller; enforce published PII grants here.
    if (
      await this.store.rawOne(
        "SELECT id FROM aido_agent_staged_blobs WHERE id=?",
        blob.id,
      )
    )
      return;
    const rules = await this.grants(actor, "employees", "read");
    if (
      rules !== null &&
      !rules.some(
        (r) =>
          r.pii &&
          this.match(r, actor, {
            tenant: blob.tenant,
            owner: blob.owner,
            id: blob.id,
          }),
      )
    )
      fail(404, "File unavailable.");
  }
}
