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
