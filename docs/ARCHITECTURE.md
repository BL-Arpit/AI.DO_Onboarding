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
