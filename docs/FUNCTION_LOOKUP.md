# Function, Variable & Import Lookup Table

## 1. `app/agent/` (LLM Loop & Tools)
- **`app/agent/llm_client.py`**
  - **Imports:** `json`, `os`, `httpx`
  - **Key Variables:** `DEFAULT_MODEL` (from `GROQ_MODEL` env, default Qwen), `DEFAULT_BASE_URL` (from `GROQ_BASE_URL` env)
  - **Functions:**
    - `LLMClient.__init__(api_key, model, base_url, transport)`: Configures HTTP client (supports `MockTransport` in tests).
    - `LLMClient.chat(messages, tools, temperature, max_tokens)`: Sends chat completion request and parses tool calls.
- **`app/agent/tools.py`**
  - **Imports:** `json`, `app.security.policy`, `app.engine.query_compiler`, `app.services.pending_actions`
  - **Key Variables:** `TOOL_SCHEMAS` (JSON-schema definitions for `describe_schema`, `find_entities`, `query_records`, `propose_change`, `run_action`, `start_workflow`, `advance_workflow`, `open_sheet`, `generate_document`, `search_help`, `propose_config_patch`, `confirm_pending`, `cancel_pending`)
  - **Functions:**
    - `dispatch_tool(name, args, ctx, db)`: Validates `args` against `TOOL_SCHEMAS`, checks `authorize()`, and routes read vs. write-proposal tools.
- **`app/agent/loop.py`**
  - **Imports:** `time`, `app.agent.llm_client`, `app.agent.tools`, `app.security.policy`
  - **Key Variables:** `OUTAGE_MESSAGE` (`"The assistant is temporarily unavailable. No changes were made; please retry."`), `MAX_STEPS`, `MAX_SECONDS`
  - **Functions:**
    - `run_agent_v2(thread, user_message, ctx, db)`: Runs the bounded tool loop, enforces step/time/token budgets, and returns assistant text or a pending proposal.

## 2. `app/api/` (HTTP Endpoints)
- **`app/api/conversations.py`**
  - **Functions:** `post_turn(conversation_id, body, ...)` — `POST /api/conversations/{id}/turn` entry point; delegates to `run_agent_v2`.
- **`app/api/actions.py`**
  - **Functions:**
    - `confirm_action(token, ...)` — `POST /api/actions/{token}/confirm`; validates token and executes proposal.
    - `cancel_action(token, ...)` — `POST /api/actions/{token}/cancel`; marks proposal cancelled.
- **`app/api/onboarding.py`**
  - **Functions:** `invite_employee`, `submit_documents`, `review_document` — role-scoped onboarding & document endpoints.

## 3. `app/config_md/` (Markdown Configuration Compilers)
- **`app/config_md/company_md.py`**
  - **Functions:**
    - `parse_company_md(text)`: Forgiving parser (ignores case, typos, synonyms, bullet styles; extracts bracket hints like `(required)`, `(private)`, `(date)`).
    - `compile_company_md(parsed, db, tenant_id)`: Compiles parsed sections into `app/engine/catalog.py` tables while preserving stable item IDs.
- **`app/config_md/rules_md.py`**
  - **Functions:**
    - `parse_rules_md(text)`: Parses `# Roles`, `# Who can see what` table, `# Who can change what`, and `# Approvals`.
    - `compile_rules_md(parsed, guardrails)`: Validates against `app/policy/platform_guardrails.yaml` and emits `policy_rules` rows.

## 4. `app/engine/` (Metadata Engine, Query Compiler & Jobs)
- **`app/engine/catalog.py`**
  - **Functions:**
    - `ensure_catalog_tables(db)`: Creates the 12 metadata/engine tables (SQLite + Postgres compatible).
    - `seed_from_tenant_config(db, tenant_id, config)`: Seeds catalog tables from existing `tenants.config`.
- **`app/engine/query_compiler.py`**
  - **Functions:**
    - `compile_query(spec, tenant_id, allowed_fields)`: Compiles structured query specs into parameterized, tenant-scoped SQL (the model never writes SQL).
- **`app/engine/jobs.py`**
  - **Functions:**
    - `enqueue_job(db, job_type, payload, idempotency_key)`: Inserts a background job into the DB `jobs` table.
    - `run_pending_jobs(db)`: In-process worker that claims and executes due jobs.

## 5. `app/security/` & `app/services/`
- **`app/security/policy.py`**
  - **Functions:** `authorize(actor, resource, action, target=None)` — central runtime authorization check against compiled `policy_rules`.
- **`app/services/pending_actions.py`**
  - **Functions:**
    - `create_proposal(plan, dry_run, actor, db)`: Stores a proposal and returns a bound `confirm_token`.
    - `confirm_proposal(token, actor, db)`: Re-validates token/role/versions and executes the saga transactionally.
    - `cancel_proposal(token, actor, db)`: Cancels a pending proposal.


## 6. `app/core/` (Auth, Config, Context, Features)
- **`app/core/auth.py`** — `bootstrap_super_admin`, `hash_password`, `verify_password`, `create_session`, `get_current_user` (session, CSRF, and super-admin bootstrap).
- **`app/core/config.py`** — `Settings`, `get_settings` (reads `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_BASE_URL`, DB/feature env vars).
- **`app/core/context.py`** — `actor_context`, `pending_invite_links` (`ContextVar`s for request-scoped actor and invite staging).
- **`app/core/features.py`** — `flags`, `enabled`, `employment_enabled` (feature flag checks).

## 7. `app/repositories/` (Data Access)
- **`app/repositories/database.py`** — `connection`, `init_db` (SQLite/Postgres connection pool and schema initialization).
- **`app/repositories/conversations.py`** — `collection`, `create_thread`, `get_thread`, `append_turn` (conversation persistence).

## 8. `app/services/` (Domain Services)
- **`app/services/company_config.py`** — `get_company_config`, `update_company_config` (tenant config management).
- **`app/services/employees.py`** — `list_employees`, `create_employee`, `update_employee` (tenant-scoped employee CRUD).
- **`app/services/employee_search.py`** — `index_employee`, `search_employees` (entity search & ranking).
- **`app/services/excel.py`** — `parse_excel`, `export_excel` (bulk import/export).
- **`app/services/google_login.py`** — `verify_google_token`, `link_google_account` (Google OAuth/PKCE login & account linking).
- **`app/services/invitations.py`** — `issue`, `actor`, `resend_invite` (employee/owner invitation tokens).
- **`app/services/name_matching.py`** — `name_check` (fuzzy name matching).
- **`app/services/sheets.py`** — `for_chat`, `export_sheet` (tabular sheet viewer & export).
- **`app/services/document_preview.py`** — `render_document_page` (document image/PDF preview rendering).
