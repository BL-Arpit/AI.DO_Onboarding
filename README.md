# AI.DO — existing database, Python agent pipeline, React UI

The production React interface is restored from the actual **RBAC-vision** branch at commit `7bcc883`: its dark chat shell, Onboarding selector, + action menu and composer. The account rail is removed and Sign out sits below the composer. There is **one ongoing chat**, as clarified, with no history picker or multi-chat navigation. Python remains the model-driven agent pipeline; the existing databases are retained.

## Deploy on the existing Render service

1. Commit these application files to the deployed branch. Keep the existing database and environment variables, especially `DATABASE_URL`, `MONGODB_URI` and `MONGODB_DATABASE`.
2. Use the root **Dockerfile**, with `DATABASE_LAYOUT=existing`. Remove any old custom start-command override such as `uvicorn app.main:app`; the image starts the JavaScript platform and Python agent together.
3. Keep your existing Groq/model credentials. `GROQ_MODEL=qwen/qwen3.8-27b` remains supported by the request profile in `config/runtime.json`. Set `APP_URL` to the public service URL, or use Render's `RENDER_EXTERNAL_URL`.
4. Deploy and sign in again. Existing user IDs and password hashes remain in their native tables. No new administrator is created when users already exist.

Python runs only the model/tool loop in `agent/pipeline.py`. JavaScript supplies authenticated tools, transactions, database compatibility, document/mail connectors and history reading. React supplies the interface. Python does not import the old application database repository or need psycopg/libpq.

## Interface and ongoing history

`frontend/src/main.jsx` is the production entry copied from RBAC-vision. Request/result adapters connect that UI to the current generic runtime. The earlier AgentWorkspace modules are not mounted. Source details and hashes are in `docs/UI_SOURCE.md`.

The branch's + menu provides role-specific actions. Tasks are sent to the model with supplied form details; it selects the available tools. Review cards confirm through the existing CSRF-protected proposal API. They do not rely on model-generated “Confirm” text to commit writes. Identity is read from the authenticated account. Assistant text is displayed without Markdown decoration.

The ongoing conversation has a stable user/company identifier across reloads. Its timeline reads original private MongoDB messages and `_pages` archives, plus earlier runtime SQL messages belonging to the same authenticated account/company. Native SQL history is a fallback when no original Mongo conversation exists. Older messages remain paginated through Load earlier messages. Continuing the conversation writes only new runtime messages; it does not copy, migrate or delete source history. Old confirmation tokens and saved agent state are not restored.

Keep the existing `MONGODB_URI`, `MONGODB_DATABASE` and `MONGODB_CONVERSATION_COLLECTION` (default: `agent_private_threads_v2`). Mongo connectivity failures are reported rather than treated as an empty history. The native business tables and database URL remain unchanged.

## Approver

The `hr_approver` role, owner invitation recipe and onboarding approval actions are implemented. A submitted application can be approved by a separate authorized approver; the employee cannot approve their own application and the last maker cannot approve their own changes. Invitation and role creation must also satisfy the existing database's policy and role constraints. The update does not change those native constraints or create a live approver account automatically. Use Invite approver in the + menu, then provide the requested invitation details.

## Existing business data and permissions

Native users, employees, documents/uploads, offers/files, requests and workflow tables remain authoritative. Namespaced `aido_agent_*` tables/views hold new sessions, proposals, staged files, settings translations and runtime metadata. No business table is dropped, renamed or migrated. Both compiled `spec` policies and the older `scope`/`effect`/`conditions_json` policy layout are recognized. Explicit denies prevail. Undocumented condition predicates remain blocked; they are never ignored to grant access.

Run the read-only schema preflight from the package root:

```sh
node --env-file-if-exists=.env scripts/check-existing-db.mjs
```

Keep the existing private `.env` if used locally. The example file contains placeholders, not replacement credentials. For separate services use Compose; it uses the supplied database URL rather than provisioning a new database.

Settings changes publish through the generic configuration recipe. The earlier raw prose authoring language and native permission-edit publication are not implemented by this interpreter; unsupported edits fail explicitly. Model/tool definitions and recipes remain validated configuration, not arbitrary generated application code.

## Verification

```sh
npm --prefix platform ci
npm --prefix platform test
python -m pytest agent/test_pipeline.py agent/test_provider.py
npm --prefix frontend ci
npm --prefix frontend test -- --run
npm --prefix frontend run build
```

Optional PostgreSQL checks use a dedicated disposable test database. Set `PG_TEST_URL` and `PG_HISTORY_TEST_URL`; compatibility-fixture resets additionally require explicit `ALLOW_TEST_DATABASE_RESET=yes` and must never point at production. `RUN_AGENT_INTEGRATION=1` enables the real Python bridge test.

Local checks pass; the user's live Render deployment, MongoDB, PostgreSQL and model/mail accounts have not been accessed or changed. The supplied private environment file is not included in the package.
