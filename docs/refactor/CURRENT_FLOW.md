# Current flow — recorded before Agent V2 implementation

Inspected rbac-config ad1f0e4; work branch refactor/agent-v2. Previous conversation/offer fixes are already upstream. cleanup-groq is c58e517, an ancestor; no blind repeat of its deletions.

POST /api/conversations/{id}/turn authenticates cookies/CSRF and acquires a per-user Mongo lease. The router deep-copies state and calls onboarding_agent.reply_to. Shared controls handle cancellation and some questions, followed by policy_answers/identity shortcuts. With a provider, smollm_agent builds SQL context and a role-filtered tool catalog; Groq native tools or GGUF decide. Without a provider, workflow, HR, administration and customer-setup parsers run. Typed UI actions and confirmations invoke existing authorizing services. Mongo stores the conversation/proposal; SQL stores business data/audit. A 429 preserves draft state and appends a typed blocked response. Context indexing drains afterwards.

Optional features use SQL feature_confirmations. Old unmounted SQL chat already created pending_actions with different columns. The replacement must migrate that table additively. Auth, OAuth, OCR and non-chat API schemas must remain unchanged.

Existing core metadata requires name/email/phone text, supports four field types, PAN/Aadhaar and bank proof, and three onboarding states. Current roles are super_admin/owner/hr_admin/employee; SQL and current_user restrict names. Manager is not currently supported.

## Contradictions verified in the brief

- check_config.py already validates live Groq, not the dead Provider.
- Docker already builds React; root already returns 503 frontend not built. The old workspace copy is absent.
- Retained tests import old APIs/Provider, so these fail the brief's own Tier A no-live-reference definition.
- The supplied starter adds DOJ, department, reports-to, bank details, extra documents and six steps. It cannot also reproduce today's three required core fields, existing document set and three states exactly. Preserve today's default; expanded sample is a separate template.
- Illustrative rules grant Owner rename and add Manager. Today's policy reserves rename for super admin and has no Manager. Seed actual semantics.
- Zero old intent routing conflicts with retaining the default old path until shadow equivalence. New-agent routing must be LLM-only; old modules remain until that gate passes.
