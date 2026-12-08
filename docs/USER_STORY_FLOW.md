# User Story Flows: End-to-End Code Walkthroughs

This document walks through **four complete user stories** showing how every layer of the codebase works together.

---

## Story 1: Onboarding a New Employee (Typos + Multi-Step Saga)
**User types:** `"wnat to add emploee rahul as accountant, send offer"`

1. **HTTP Entry (`app/api/conversations.py` -> `post_turn`)**
   - Authenticates the session (`actor_context`, `tenant_id`, `role`).
   - Loads the conversation thread from `app/repositories/conversations.py`.
   - Calls `run_agent_v2(...)` in `app/agent/loop.py`.
2. **Context & Authorization (`app/agent/loop.py`, `app/security/policy.py`)**
   - Builds the generic system prompt (~40 lines).
   - Filters tools by `role` using `authorize()`.
   - Loads the last $N$ turns and any active `pending_actions` token.
3. **LLM Tool Loop (`app/agent/llm_client.py` -> `LLMClient.chat`, `app/agent/tools.py` -> `dispatch_tool`)**
   - Model calls `find_entities(query="rahul", entity_type="employee")` to check for existing/duplicate records.
   - `dispatch_tool` validates the JSON schema, `authorize()` scopes the query to `tenant_id`, and `compile_query()` in `app/engine/query_compiler.py` runs parameterized SQL.
   - Model then calls `propose_change(...)` / `start_workflow(...)` for the ordered bundle:
     1. Create employee record (`Rahul`, `Accountant`)
     2. Enqueue offer-letter generation & email job (`app/engine/jobs.py` -> `enqueue_job`)
4. **Proposal Returned (`app/services/pending_actions.py` -> `create_proposal`)**
   - Nothing is written to the DB yet.
   - Server computes a dry-run preview (affected row count, sample, what will **not** change) and issues a `confirm_token` bound to `(plan_hash, user_id, tenant_id, role_snapshot, expiry)`.
   - UI renders the generic Proposal Card (**Confirm** / **Cancel**).
5. **User Confirms (`app/api/actions.py` -> `confirm_action` -> `confirm_proposal`)**
   - `POST /api/actions/{token}/confirm` re-validates the token, role, row versions, and `platform_guardrails.yaml`.
   - Executes each saga step transactionally with an `idempotency_key`; stops on first failure and reports exact state reached.
   - Writes an audit log and stores the turn trace.

---

## Story 2: Querying Records with Role-Scoped Visibility
**User types:** `"show me rahul's salary and bank details"`

1. `post_turn` -> `run_agent_v2` loads the user's `role` (e.g. `HR Admin` vs `Owner`).
2. Model calls `query_records(resource="employees", filter={"name": "rahul"}, fields=["salary", "bank_account"])`.
3. `dispatch_tool` calls `authorize(actor, resource="salary_bank", action="read")` in `app/security/policy.py`.
4. `authorize()` checks compiled `policy_rules` (from `rules.md`):
   - If `Owner`: allowed -> `compile_query()` fetches and returns the masked/scoped rows.
   - If `HR Admin`: denied (`hidden` in `rules.md`) -> tool returns an authorization denial fact; model explains that salary & bank details are restricted for `HR Admin`.

---

## Story 3: Changing Configuration via Chat
**User types:** `"add emergency contact to employee details"`

1. `run_agent_v2` recognizes a configuration request and calls `propose_config_patch(target="company.md", change="Add '- Emergency contact (phone)' under Employee details we collect")`.
2. `parse_company_md` + `compile_company_md` (`app/config_md/company_md.py`) runs a dry-run compilation:
   - Checks `platform_guardrails.yaml` (`app/policy/platform_guardrails.yaml`).
   - Computes the impact preview (new catalog field, default visibility, affected list/form views).
3. `create_proposal` returns a `confirm_token` to the authorized approver (`Owner` / `Super Admin`).
4. On `POST /api/actions/{token}/confirm`, the server updates `company.md`, increments the config version, and updates the catalog tables (`app/engine/catalog.py`).

---

## Story 4: Background Jobs (Offer Email & SLA Reminders)
1. When an action enqueues background work (e.g., sending an offer email or scheduling an SLA reminder), `enqueue_job(db, job_type, payload, idempotency_key)` writes a row to the DB `jobs` table (`app/engine/jobs.py`).
2. The in-process worker calls `run_pending_jobs(db)` to claim due jobs, execute them idempotently, and mark them `completed` or `failed` with retry backoff — no Celery or Redis required.
