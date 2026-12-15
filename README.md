# AI.DO — existing database, Python agent pipeline, React UI

The earlier React interface, fonts and palette are retained. The global left sidebar is removed; the other screens remain reachable through top controls. Sign out stays at the bottom. Conversation replies use plain, natural text.

## Deploy on the existing Render service

1. Commit these application files to the deployed branch. Keep the existing database and environment variables, especially `DATABASE_URL`, `MONGODB_URI` and `MONGODB_DATABASE`.
2. Use the root **Dockerfile**, with `DATABASE_LAYOUT=existing`. Remove any old custom start-command override such as `uvicorn app.main:app`; the image starts the JavaScript platform and Python agent together.
3. Keep your existing Groq/model credentials. `GROQ_MODEL=qwen/qwen3.8-27b` remains supported by the request profile in `config/runtime.json`. Set `APP_URL` to the public service URL, or use Render's `RENDER_EXTERNAL_URL`.
4. Deploy and sign in again. Existing user IDs and password hashes remain in their native tables. No new administrator is created when users already exist.

Python runs only the model/tool loop in `agent/pipeline.py`. JavaScript supplies authenticated tools, transactions, database compatibility, document/mail connectors and history reading. React supplies the interface. Python does not import the old application database repository or need psycopg/libpq.

## Restored screens and conversation history

Top controls open company setup/settings, employee records, available tasks, onboarding review, offers and password changes according to the signed-in user's permitted capabilities. Owners with approver-invitation permission also have an Invite approver shortcut. File attachment and reviewed action cards remain in the conversation.

Chat history appears in a selector above the conversation. The latest saved chat loads on sign-in instead of creating an empty chat on every page load. New chat is explicit. Load older messages pages backwards through the full available conversation, including archive windows. Switching conversations clears transient draft/result cards so they are not shown in another chat.

The history adapter reads three existing sources:

- Current SQL agent conversations in namespaced runtime tables.
- Original private MongoDB conversations and their `_pages` archive collection, using the existing `MONGODB_URI`, `MONGODB_DATABASE` and `MONGODB_CONVERSATION_COLLECTION` (default: `agent_private_threads_v2`).
- Older native SQL `chat_conversations` and `chat_messages` tables where the known schema is present.

Original MongoDB and native SQL history is read in place. It is not migrated or deleted. Continuing an earlier chat saves only its new continuation in namespaced SQL runtime state. Old leases, saved agent state and confirmation tokens are never restored. Historical proposals are displayed read-only; request a fresh proposal before changing records. Only the authenticated user's conversations are returned. Connection failures produce a visible warning rather than silently hiding the problem.

## Approver

The `hr_approver` role, owner invitation recipe and onboarding approval actions are implemented. A submitted application can be approved by a separate authorized approver; the employee cannot approve their own application and the last maker cannot approve their own changes. Invitation and role creation must also satisfy the existing database's policy and role constraints. The update does not change those native constraints or create a live approver account automatically. Use the available invitation form to invite the intended person.

## Existing business data and permissions

Native users, employees, documents/uploads, offers/files, requests and workflow tables remain authoritative. Namespaced `aido_agent_*` tables/views hold new sessions, proposals, staged files, settings translations and runtime metadata. No business table is dropped, renamed or migrated. Both compiled `spec` policies and the older `scope`/`effect`/`conditions_json` policy layout are recognized. Explicit denies prevail. Undocumented condition predicates remain blocked; they are never ignored to grant access.

Run the read-only schema preflight from the package root:

```sh
node --env-file-if-exists=.env scripts/check-existing-db.mjs
```

Keep the existing private `.env` if used locally. The example file contains placeholders, not replacement credentials. For separate services use Compose; it uses the supplied database URL rather than provisioning a new database.

Guided settings publish through the generic configuration recipe. The earlier raw prose authoring language and native permission-edit publication are not implemented by this interpreter; unsupported edits fail explicitly. Model/tool definitions and recipes remain validated configuration, not arbitrary generated application code.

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
