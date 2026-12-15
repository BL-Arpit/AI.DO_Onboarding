# AI.DO — Python agent pipeline + React

This package keeps your existing database. Python runs the model/tool loop in `agent/pipeline.py`; React is the frontend. JavaScript supplies authenticated tools, connectors and transactions. Operation recipes and company fields are configuration in `config/`.

## Deploy to your existing Render service

1. Commit this package on a new branch and select that branch for the service. Keep your current branch for rollback. Keep your existing Render database and its exact `DATABASE_URL` environment value.
2. Use the **root Dockerfile** (Docker deployment). Remove any old custom start command such as `uvicorn app.main:app`; the image starts both the Python agent and JavaScript platform using `scripts/start.mjs`.
3. Set `DATABASE_LAYOUT=existing`. Keep the existing model/API credentials; set `LLM_MODEL` or `GROQ_MODEL` to your selected provider model. Set `APP_URL` to your public service URL, or let `RENDER_EXTERNAL_URL` supply it. Existing SMTP/Google credentials remain environment settings.
4. Deploy. Sign in with your existing email and password. Old cookies are not reused; sign in again. No fresh administrator is created when users already exist.

The Python image no longer imports the old PostgreSQL repository or `psycopg`. PostgreSQL access uses the JavaScript `pg` driver, avoiding the reported missing `libpq` startup error.

## Existing data

The adapter reads and writes native `users`, `employees`, `documents`/`document_uploads`, `offer_letters`/`offer_files`, `employee_requests` and `workflow_instances`/`workflow_tasks` where present. Original IDs and password hashes stay in place. Namespaced `aido_agent_*` tables/views store new agent sessions, proposals, staged uploads, translated company settings and runtime metadata in the **same database**. No business table is dropped, renamed or migrated. Existing jobs and chats are retained; old pending actions, sessions and job queues are not replayed by the new runtime.

Native company configuration is translated on first connection. Native policy rules remain additional restrictions; unsupported layouts fail preflight instead of inferring permissions. Custom entities use native `meta_records` when available. The agent still uses validated tools and transaction checks; model output cannot execute arbitrary SQL. Business recipes, validation and access controls still exist: this is agent driven, not free of all programmed logic.

Run the read-only schema check from the package root before deployment when a suitable Node 24 environment is available:

```sh
node --env-file-if-exists=.env scripts/check-existing-db.mjs
```

Keep your existing `.env`; do not replace credentials with example values. For separate containers use `docker compose up --build`; this compose file uses the URL in `.env` and does not provision a new PostgreSQL database. SQLite requires the existing database file mounted at `DATABASE_PATH`.

## Validation

```sh
cd platform && npm ci && npm test
cd ../agent && python -m pytest test_pipeline.py
cd ../frontend && npm ci && npm test -- --run && npm run build
```

Compatibility fixtures derive from the supplied original application schemas. The package was tested locally; your live Render database and deployment have not been accessed. An unexpected older schema is rejected with the missing table/column rather than changed automatically.

## Policy layout compatibility update

The adapter accepts both compiled `spec` rules and older `scope` / `effect` / `conditions_json` rules. Legacy `employee` resource names map to `employees`; `all` means access within the current tenant. Explicit deny rules override grants. Original policy rows and table definitions are untouched. Nonempty legacy conditions have no documented expression language in the archived schema and remain blocked; they are never discarded to grant access. Startup reports the detected layout and untranslated rule count. Run the schema preflight to report columns and counts without printing condition values.

For the reported Render error, replace the application files from this updated package, push to the deployed branch and redeploy with the existing root Dockerfile. Keep DATABASE_URL and DATABASE_LAYOUT=existing. The missing `.env` notice is expected when Render supplies environment variables; it did not cause the reported policy preflight failure.

## Original UI restored; Groq/Qwen connection handling

The React frontend now uses the original AgentWorkspace, AuthScreen, ConfigStudio and CatalogWorkspace components, fonts and unchanged CSS from the earlier app. An API compatibility layer connects those screens to the existing generic JavaScript runtime. Python remains only the model/tool pipeline. This update includes the earlier same-database and policy-layout fixes.

Keep your existing Groq environment variables. The supplied model ID `qwen/qwen3.8-27b` remains unchanged. `config/runtime.json` supplies `reasoning_effort: none` for this model; `LLM_REASONING_EFFORT` or `GROQ_REASONING_EFFORT` can override it. The authenticated user profile is passed in agent context and available through `get_current_user`. Authentication, rate limits, timeout, request rejection and empty/output-limited model responses now have separate diagnostics. The supplied environment file and credentials are not included in this package.

The connection failure shown in chat did not include its underlying exception. It is not proof that the configured model or key is invalid. The provider connection was not tested against the user's live Groq account. If it still fails after deployment, the chat error category and sanitized Render log code/status will identify the next issue.

Guided company settings publish through the generic configuration recipe. Native database policies remain authoritative. The older raw prose authoring language and permission-edit publication are not implemented by the generic runtime: unsupported edits are rejected explicitly rather than silently applied. Current native policies and fields are preserved.

## Plain conversational messages

The agent is instructed to answer naturally in plain sentences, without Markdown decoration, canned identity introductions or unnecessary email addresses. Identity still comes from authenticated account data, not a fixed name/company reply. The React renderer removes common Markdown delimiters from assistant prose, including older saved answers; user messages are displayed unchanged. Review and confirmation cards remain available for real actions. The main workspace uses a plain chat layout with no sidebar, drawer, history navigation or workspace menu. Sign out is the only bottom account control. Existing conversations are retained in storage.

## Plain chat layout

The sidebar and top navigation menu are removed. The current conversation scrolls above the composer; Sign out remains at the bottom, including on mobile. File attachment and reviewed action cards remain available in chat. No saved conversations or database records are deleted.
