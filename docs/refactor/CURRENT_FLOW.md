# Current Chat Turn Flow (Baseline on `rbac-config`)

Recorded before any refactoring changes on branch `refactor/agent-v2` (from `rbac-config`).

## Entry Point
1. `POST /api/conversations/{thread_id}/turn` in `app/api/conversations.py` (`turn()`).
2. Authenticates via `write_access` (`current_user` + `X-CSRF-Token` HMAC check).
3. Acquires a lease on the MongoDB thread (`conversations.acquire(user_id, thread_id)`), clones `thread["state"]`.
4. Calls `app.chat.onboarding_agent.reply_to(thread, state, body, user)`.

## Inside `reply_to(thread, state, turn, user)`
1. **Command normalization**: `conversation_controls.normalize_command(turn.text)` fixes a few hardcoded typos (`apoint`/`appointt`, `renmae compny`).
2. **Deterministic controls (`conversation_controls.respond`)**:
   - Checks `CANCEL_PHRASES` or `turn.action == "cancel"` -> clears `TRANSIENT_KEYS`, advances `history_start`.
   - Regex/keyword shortcuts for: `"is she added"`, `"can i invite hr"`, `"list hr"`, `"show me all passwords"`, `"joining date"`, `"offer letter"`, employee salary/correction/document/PAN/Aadhaar/bank questions, compound HR+company name questions, `"what can i do"`, and HR draft field edits.
3. **History slicing**: `planner_history` strips `provider_blocked` turns from `thread["messages"][start:]`.
4. **Policy shortcuts (`policy_answers.respond`)**:
   - Regexes for company name, `"can I rename company"`, `"what can I do"`, `"what does hr do"`, `"does asking change anything"`, `"rename_company"` slot-filling.
5. **Identity shortcuts (`services.identity.direct_question` / `reply`)**:
   - Direct SQL reads for `"who am i"`, `"who is owner"`, etc.
6. **Control word promotion**:
   - `PRIMARY_CONTROL_WORDS` (`"yes invite"`, `"yes please"`, `"go ahead"`, `"yes submit"`, `"yes approve"`, `"never mind"`) promote to `action="confirm"` / `"cancel"` if `state.get("pending")`.
7. **Primary LLM Planner (`smollm_agent.run`)**:
   - Triggered if `turn.action is None`, `provider_settings.enabled()` is True, not `turn.setup`, not `turn.organization_id`, and not in `PRIMARY_CONTROL_WORDS`.
   - `planner_context.build(thread, state, user)` assembles `business` (role, actor, company, owner_assigned, fields, documents, `current_accounts`, `company_accounts`, `selected_employee`, `employee`) + `task_draft`/`pending`/`draft`.
   - `smollm_agent.choose()` filters `TOOL_CATALOG` (34 tools) by role, then calls either:
     - `groq_provider.decide()` (native OpenAI-compatible `tool_calls` with `tool_choice="required"`, `parallel_tool_calls=False`, `ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"`, `DEFAULT_MODEL = "qwen/qwen3.8-27b"`).
     - Or local GGUF `llama_cpp` with `<action>...</action>` XML tags + `ast.parse`.
   - `_validate_evidence()` checks that `name`, `email`, `phone`, `organization_name`, `target` appear in recent user messages or context.
   - Dispatches to `company_plans.execute_plan`, `administration_agent.respond`, `onboarding.*` handlers, or `employee_draft` / `invite_hr` / `query_fields` / etc.
   - Writes return a `confirmation` dict stored in `state["pending"]` (token in `state["pending"]["id"]`).
   - Reads/cards go through `smollm_agent.grounded_reply()` (which either formats card rows directly or calls `groq_provider.text()` / `_generate()`).
8. **Legacy/Deterministic Fallbacks (when `provider_settings.enabled()` is False, or `turn.action` is set, or `PRIMARY_CONTROL_WORDS`)**:
   - `workflow_guide.respond` -> `explain_help`
   - `hr_conversation.respond`
   - `administration_agent.respond`
   - `customer_setup.respond` (for `super_admin`)
   - `onboarding_agent._legacy_reply_to` (regex `_intent()` + `local_models.predict_intent()` TextCNN)

## Post-Turn (`conversations._run_action`)
1. If `FEATURE_SHEET_VIEWER` is enabled and `data` is `employees`/`hr_admins`/`accounts`, `sheets.for_chat()` creates a `sheet_artifacts` row and attaches `data["sheet"]`.
2. Strips `invite_link` from persisted `stored_data` if `FEATURE_GOOGLE_LOGIN` is enabled.
3. Persists turn + `state` to MongoDB via `conversations.finish()`.
4. Drains up to 10 `search_index_outbox` items to Qdrant (`context_index.drain()`).

## Confirmation Flow (Currently Split)
- **Chat confirmations**: `POST /api/conversations/{thread_id}/turn` with `action="confirm"` or typed `"confirm"`/`"yes"`, handled by `onboarding_agent._execute()` or `customer_setup.respond()`.
- **Feature confirmations**: Separate `feature_confirmations` table + `feature_actions.propose()`/`consume()`, with separate `/preview` and `/confirm` or `/apply` routes in `company_config.py`, `offers.py`, `employment.py`, `google_login.py`, and `DELETE /api/feature-actions/{token}`.
- **Unmounted legacy**: `app/api/chat.py` (`POST /api/chat`, `POST /api/actions/{aid}/confirm`), `app/api/employees.py`, `app/api/imports.py`, `app/api/week2.py` are unmounted in `app/main.py`.
