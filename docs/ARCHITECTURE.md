# Authoritative onboarding architecture

The conversation planner requests a typed operation. The same service handlers back chat and REST. No internal HTTP round trip is required: calling a handler in process is equivalent to executing its validated business operation, with less overhead. A model never receives database credentials or executes SQL.

1. Authenticate opaque session; load current user ID, company, role and name from SQL.
2. Handle common self/owner/HR identity questions as direct SQL reads.
3. Otherwise provide the model current actor, role-visible current records, company metadata and private conversation/task state. Historical text is untrusted context, not a saved record.
4. Require a native typed tool request from the Groq planner. Unknown operations/fields or unavailable roles fail closed.
5. For reads, query current SQL; for vectors, filter first then rehydrate/recheck SQL.
6. For writes, resolve the target and validate access/fields/revision. Present a confirmation proposal. A conversational question does not confirm a write.
7. Confirmed mutation commits together with audit and index outbox entries. Index worker refreshes Qdrant after commit.
8. Render authoritative account/person cards and factual summaries without a second generative rewrite. Store the turn in the user's private Mongo conversation.

Modules:
- `app/security/policy.py`: canonical account and vector view permissions.
- `app/services/identity.py`, `app/api/identity.py`: current identity queries.
- `app/chat/planner_context.py`: current identity/role-aware prompt context.
- `app/chat/groq_provider.py`: native model tool transport; backend request required.
- `app/chat/smollm_agent.py`: compatibility module name for shared tool execution; the default Docker image uses Groq, not local SmolLM weights.
- `app/api/organizations.py`, `app/chat/company_plans.py`: register company, assign owner, rename, versioned metadata.
- `app/api/administration.py`: confirmed account changes and employee correction requests.
- `app/services/context_index.py`: allowlisted snapshots, SQL outbox, filtered vector search and SQL freshness checks.
- `app/services/chat_memory.py`: legacy import interface; transcript embedding/recall intentionally disabled.
- `app/repositories/conversations.py`: private Mongo storage, leases and confirmations.

No new payroll schema is introduced. Existing employee metadata, document verification, Gmail invitation and Google Vision flows remain. Existing records are migrated in place; no automatic purge occurs.

## Agent V2 experimental path

`FEATURE_AGENT_V2=false` is the default. On `refactor/agent-v2`, enabling it mounts
`app/api/agent_v2.py` and changes only the conversation entry point to
`app/services/agent_entry.py`. The existing HTTP-independent engine services own
validation and mutation. The agent imports those services, never route modules.
The old non-chat APIs remain mounted. This is an incomplete migration, not the
production cutover; see `refactor/IMPLEMENTATION_REPORT.md`.

The new loop has one generic prompt and fourteen native tools. Its budget is eight
model calls, thirty seconds and 16,000 tokens per turn. Server JSON Schema checks
all tool arguments. One invalid tool call can be repaired. No provider outage
falls through to the old intent router. Reads return scoped SQL facts to the model;
writes return an actor-bound confirmation proposal. If a write commits and the
model cannot summarize it, the recorded action-result card remains authoritative.

`company.md` and `rules.md` are the authoring documents stored in each immutable
`config_versions` row. Runtime reads use compiled catalog tables, not Markdown.
The guided editor serializes the same documents that the raw editor parses.
Preview never changes the employee schema. Publish reruns the compiler inside the
confirmation transaction and archives removed field definitions. Core employee
identity columns stay typed; custom fields use the existing validated `metadata`
JSON column. This avoids tenant-authored DDL and preserves compatibility with old
records. SQL identifiers and casts are emitted from a fixed compiler; values and
JSON keys are parameters. Searchable-field indexes and arbitrary custom entities
are not implemented in this checkpoint.

Tables are additive and tenant-scoped: `meta_entities`, `meta_fields`,
`meta_relations`, `meta_actions`, `meta_views`, `meta_workflows`,
`document_requirements`, `policy_rules`, `config_versions`, `meta_records`,
`record_history`, `org_positions`, `workflow_instances`, `workflow_tasks`,
`domain_events`, `jobs`, `agent_traces`, `agent_step_results`, `engine_audit`,
`engine_attachments`, and `personal_views`. Existing `pending_actions` receives
additional columns instead of being recreated. Detailed declarations are in
`app/engine/storage.py` and `refactor/verification/engine-schema.json`.

Registry actions share propose/confirm/cancel. Tokens are opaque; only their hashes
are persisted. Each step commits with its idempotency result and audit record.
References to an earlier step's result are resolved during preview using virtual
records and again during execution using actual results. Failure stops the bundle;
creation can be compensated by archiving the employee and disabling its new login.
Committed non-compensatable steps are reported explicitly. Process-crash recovery
for a running saga is still a cutover blocker.

SQL jobs have a bounded retry count, leases and stable idempotency keys. Invitation
jobs contain identifiers, not credentials. Passwords or invitation links exist only
in delivery memory; SQL retains password/token hashes. A job from a plan waits for
completion and is cancelled when the plan stops. Retries skip activated accounts.
External Gmail delivery remains at-least-once: acceptance followed by a lost response
can cause duplicate delivery. No exactly-once email claim is made.

The catalog drives the experimental employee-create form, paged grid and CSV/XLSX
exports. Every read rechecks policy and active columns; exports reuse existing
formula-safe helpers. Views are bound to user, tenant and expiry. Existing legacy
forms, OCR completeness and letter configuration have not all migrated to it.
