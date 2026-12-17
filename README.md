# AI.DO — existing database, Python agent pipeline, React UI

The production React interface retains the **RBAC-vision** continuous-chat layout, Onboarding selector and + action menu, with a white palette, modest rounded corners and an original AI.DO vector mark. Signed-in identity and Sign out are at the top right. The account rail, starter prompts and copy below the composer are removed. There is **one ongoing chat** with no history picker. Python remains the model-driven agent pipeline; existing databases are retained.

## Deploy on the existing Render service

For an existing service, merge render.env into Environment after verifying the tunnel address. Clear OLLAMA_API_KEY. Keep database, MongoDB, and Google credentials unchanged. Use /health for health checks. Only use render.yaml for a new service with an existing AI.DO database. Supply the verified tunnel base URL ending in /v1 and add existing MongoDB settings if used.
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

HR admins can approve another person's submitted onboarding, including an application they prepared. No one can approve their own onboarding. The `hr_approver` and legacy `operation` checker roles can review documents, approve onboarding and return an application for correction; they cannot create employees, edit their details, administer accounts or change settings. Use Invite approver in the + menu to invite a checker. Native database permissions and role constraints remain additional checks; no live account or native permission rule is changed by this package.

## Owner capacity in company configuration

`config/company.json` supplies defaults; each company's published configuration can override them:

```json
"access": {
  "role_limits": { "owner": null, "super_admin": 1 },
  "require_different_maker": false
}
```

`owner: null` allows any number of owners. A positive integer such as 5, 10 or 25 sets that company's active-owner cap. There is no fixed two-owner cap. The generic invitation interpreter checks current active accounts plus invitations in the pending plan. Confirmation rechecks settings and rejects stale proposals. Existing accounts are not removed when a cap is lowered.

Change this through the company configuration publication flow; authorized agents discover the full current configuration and propose the updated document for confirmation. Defaults also apply to older saved company configurations missing the access section, without rewriting native rows. Owner-invitation permissions remain controlled by `config/blueprint.json` and native policy; capacity does not grant permission to invite.

Setting `require_different_maker` to true additionally prevents the last person who edited an application from approving it. The default false allows HR to prepare and approve another employee's onboarding. Self-approval is always forbidden.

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

## Role lists and empty results

The agent uses `list_accounts` for role rosters, with optional `group` or `roles` filters. `config/blueprint.json` defines `account_groups.hr_approvers` as HR admins and dedicated checker roles; membership is configuration, not a Python intent handler. Queries use the existing users table and intersect company and native read permissions. Empty employee/workflow collections do not establish whether approver accounts exist.

When a requested list is empty, the agent is instructed to reply only “The list is empty.” Empty structured tables are omitted, including older saved result cards. Identical cards are deduplicated within a turn. Assistant prose does not render SVG; stray SVG blocks and standalone SVG labels are removed. This does not modify source history.

## Groq / local Ollama selection

The chat header provides a model provider selector when profiles are configured. The supplied environment template selects Qwen 2.5 7B. For an existing .env, verify the temporary tunnel in .env.example belongs to you, run `node scripts/use-qwen.mjs` and rebuild both services. This clears OLLAMA_API_KEY and retains Groq credentials. For hosted deployments copy the model variables into the service environment. Chat history and workspace context go to the selected model. See `docs/OLLAMA.md` for Windows/Linux commands, environment settings and Render connectivity. Groq credentials are retained and never forwarded to Ollama.
