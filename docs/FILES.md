# File responsibilities

Generated assets are omitted. JSON, dependency manifests, the system prompt and the icon are documented here without adding fields or instructions. FILE_MANIFEST.json contains checksums.

| File | Purpose |
|---|---|
| `.dockerignore` | Keep local data, generated output and secrets out of the build context |
| `.env.example` | Document environment defaults and required secret placeholders |
| `.github/workflows/verify.yml` | Run the build and automated tests on GitHub |
| `.gitignore` | Exclude local secrets, generated builds and dependencies from version control |
| `Dockerfile` | Build the React client and run Node and Python together on Render |
| `README.md` | AI.DO — existing database, Python agent pipeline, React UI |
| `agent/context_builder.py` | Limit conversational context and select tools for simple reads |
| `agent/pipeline.py` | Authenticate internal requests and assemble the per-turn workflow |
| `agent/providers.py` | Resolve endpoint settings and issue non-streaming model requests |
| `agent/requirements.lock` | Pin the Python production dependency graph |
| `agent/requirements.txt` | List direct runtime requirements for the Python agent |
| `agent/telemetry.py` | Emit aggregate workflow counters and timing to standard output |
| `agent/test_pipeline.py` | Check schema validation, agent boundaries and proposal handling |
| `agent/test_provider.py` | Verify provider isolation, payloads and failure responses |
| `agent/test_workflow.py` | Exercise bounded retries, telemetry privacy and context selection |
| `agent/workflow.py` | Route inference, validated tool calls and review using LangGraph |
| `agent.Dockerfile` | Build the standalone Python workflow service |
| `compose.yaml` | Run the separate local development services |
| `config/agent.md` | Define model behavior and the limits of proposed actions |
| `config/blueprint.json` | Define role permissions, entity schemas and operation effects |
| `config/company.json` | Provide default organization configuration |
| `config/legacy-bindings.json` | Bind legacy tables and fields to runtime entities |
| `config/runtime.json` | Set provider allowlists, token limits and time budgets |
| `docs/ARCHITECTURE.md` | AI.DO workflow and ownership |
| `docs/FEATURE_EXECUTION.md` | How the features execute now |
| `docs/OLLAMA.md` | Groq or another PC's Ollama |
| `docs/UI_SOURCE.md` | UI source and restoration |
| `docs/VALIDATION.md` | Verification |
| `frontend/index.html` | Mount the React application |
| `frontend/package-lock.json` | Lock the JavaScript dependencies for reproducible builds |
| `frontend/package.json` | Define JavaScript dependencies and run commands |
| `frontend/public/assets/favicon.svg` | Provide the browser tab icon |
| `frontend/src/AuthScreen.jsx` | Render the Google sign-in link |
| `frontend/src/employee.jsx` | Display employee profiles, evidence requirements and document previews |
| `frontend/src/login.jsx` | Render password access and configured Google authentication |
| `frontend/src/main.jsx` | Coordinate the chat workspace, session and conversation controls |
| `frontend/src/message-text.js` | Normalize assistant text for presentation |
| `frontend/src/message-text.test.js` | Regression tests for message-text — Normalize assistant text for presentation |
| `frontend/src/messages.jsx` | Display user and assistant messages |
| `frontend/src/results.jsx` | Select the appropriate view for each conversation result |
| `frontend/src/settings.jsx` | Render schema editing, accounts and access requests |
| `frontend/src/style.css` | Style the responsive login, conversation and review screens |
| `frontend/src/ui.jsx` | Share labels, form fields, buttons and reusable card primitives |
| `frontend/src/useAttachment.js` | Validate file selection and stage attachments in the active thread |
| `frontend/src/vision-results.jsx` | Render runtime cards and submit explicit review decisions |
| `frontend/src/vision-results.test.jsx` | Regression tests for vision-results — Render runtime cards and submit explicit review decisions |
| `frontend/src/vision-transport.js` | Translate client requests into platform APIs and normalize responses |
| `frontend/src/vision.test.jsx` | Regression tests for vision — Check active chat controls, sign-in, uploads and focus retention |
| `frontend/vite.config.js` | Configure production bundling and the development API proxy |
| `platform/package-lock.json` | Lock the JavaScript dependencies for reproducible builds |
| `platform/package.json` | Define JavaScript dependencies and run commands |
| `platform/src/approval.js` | Revalidate a reviewed plan and commit its changes atomically |
| `platform/src/auth.js` | Verify credentials, manage sessions and throttle authentication |
| `platform/src/connectors.js` | Provide document, spreadsheet, OCR and delivery adapters |
| `platform/src/conversation-history.js` | Merge current and historical private conversations with pagination |
| `platform/src/engine.js` | Expose authorized record queries, proposals and exports |
| `platform/src/expressions.js` | Evaluate declarative workflow expressions |
| `platform/src/legacy-policy.js` | Translate existing business policies into runtime rules |
| `platform/src/legacy-store.js` | Map existing database tables to the runtime storage contract |
| `platform/src/legacy-ui.js` | Adapt older client operations and cards to the current API |
| `platform/src/memory.js` | Index eligible workspace content and validate semantic search hits |
| `platform/src/model-providers.js` | Expose configured provider labels and calculate lease deadlines |
| `platform/src/planner.js` | Evaluate operation effects and construct a proposed change set |
| `platform/src/policy.js` | Load business definitions and validate configuration, scopes and schemas |
| `platform/src/registry.js` | Declare the model tool catalog and JSON argument schemas |
| `platform/src/runTurn.js` | Acquire the thread lease, issue a scoped capability and persist the response |
| `platform/src/server.js` | Route HTTP requests and enforce session, origin and CSRF boundaries |
| `platform/src/stageUpload.js` | Validate, extract and stage files for the current conversation |
| `platform/src/startLogin.js` | Handle password authentication, invitations and Google OAuth |
| `platform/src/store.js` | Manage SQL storage, transactions and database layout selection |
| `platform/src/telemetry.js` | Record request outcomes and latency without request bodies |
| `platform/src/tools.js` | Dispatch validated tools through authorized platform services |
| `platform/src/workflow-history.js` | Rehydrate actor-scoped approval checkpoints for chat and model context |
| `platform/test/bridge.test.js` | Regression tests for bridge — Exercise the client, platform and real agent against a simulated provider |
| `platform/test/engine.test.js` | Regression tests for engine — Expose authorized record queries, proposals and exports |
| `platform/test/existing.test.js` | Regression tests for existing — Exercise compatibility with existing business tables |
| `platform/test/fixtures/antigravity-schema.json` | Describe an existing schema for compatibility tests |
| `platform/test/fixtures/existing-policy.json` | Supply a sample business policy for compatibility tests |
| `platform/test/fixtures/existing-postgres.sql` | Create synthetic existing-schema PostgreSQL tables for tests |
| `platform/test/fixtures/existing-sqlite.sql` | Create synthetic existing-schema SQLite tables for tests |
| `platform/test/history.test.js` | Regression tests for history — Check conversation ownership, pagination and history sources |
| `platform/test/legacy-ui.test.js` | Regression tests for legacy-ui — Adapt older client operations and cards to the current API |
| `platform/test/model-providers.test.js` | Regression tests for model-providers — Expose configured provider labels and calculate lease deadlines |
| `platform/test/workflow.test.js` | Regression tests for workflow — Verify persisted approval states and actor isolation |
| `platform.Dockerfile` | Build the platform service and production web assets |
| `render.env` | Supply non-secret settings for an existing Render service |
| `render.yaml` | Provision a new Render web service with external credentials |
| `scripts/check-existing-db.mjs` | Inspect compatibility of an existing database |
| `scripts/import-conversations.mjs` | Import existing conversation history into the platform |
| `scripts/init-env.mjs` | Initialize a local environment without replacing existing secrets |
| `scripts/start.mjs` | Start the agent and platform together and coordinate shutdown |
| `scripts/use-qwen.mjs` | Apply the template Qwen settings to an existing local environment |
