# AI.DO Agentic — Technical guide

See the root README for current setup, configurable Python pipeline and provider settings.

## Start the replacement folder

1. Extract the ZIP into a new folder. Keep your existing database and deployment
   environment settings; do not delete them with the old source folder.
2. Copy `.env.example` to `.env`. Generate a random `APP_SECRET` of at least 32 characters.
   Set `SUPER_ADMIN_EMAIL` and a strong `SUPER_ADMIN_PASSWORD` for initial setup. The helper generates these values.
3. Configure the values in the table below. Never commit `.env`.
4. Run `docker build -t aido-agentic .`, then
   `docker run --env-file .env -p 8000:8000 aido-agentic`.
   Set `BIND_HOST=0.0.0.0` in the container environment.
5. Open the configured `APP_URL`, sign in as super admin, and use **Set up your company**.
   Review the company and owner proposal, then confirm it.
6. The owner activates the invitation and invites HR. HR adds employees or uploads a
   workbook. Employees activate access and complete their onboarding checklist.

For local development: Python 3.12, `pip install -r requirements.lock`,
`cd frontend && npm ci && npm run build`, then run `python run.py` from the project root.
Install Tesseract and English language data for local OCR. SQLite is allowed in demo;
production requires PostgreSQL. The Docker image installs Tesseract and builds the UI.

| Value | Purpose |
|---|---|
| `APP_ENV` | `production` for deployment, `demo` for local work |
| `APP_URL`, `TRUSTED_HOSTS` | HTTPS public origin and explicit hostnames in production |
| `APP_SECRET` | Stable private session/confirmation secret |
| `DATABASE_URL` | Persistent PostgreSQL URL; use a database copy for the first migration |
| `DATABASE_PATH` | Local demo SQLite path when no PostgreSQL URL is supplied |
| `MONGODB_URI`, `MONGODB_DATABASE` | Required for private conversation storage |
| `MONGODB_CONVERSATION_COLLECTION` | Defaults to `agent_private_threads_v2`; keep separate from old chats |
| `LLM_API_KEY`, `LLM_MODEL` | Server-side tool-calling model access; choose an available model ID (existing GROQ aliases also work) |
| `LLM_BASE_URL` | HTTPS OpenAI-compatible endpoint; existing GROQ_BASE_URL also works |
| `DOCUMENT_MODE` | `tesseract` or configured `google_vision`; `mock_pan` is a test fixture |
| `GOOGLE_VISION_API_KEY` | Required only for Google Vision OCR |
| `INVITE_FROM`, `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN` | Gmail invitation and offer delivery |
| `FEATURE_GOOGLE_LOGIN` | Optional Google invitation/sign-in mode |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` | Google login OAuth credentials, separate from Gmail |

`FEATURE_AGENT_V2`, `FEATURE_COMPANY_CONFIG_MD`, `FEATURE_SHEET_VIEWER`, and
`FEATURE_OFFER_LETTER` are compatibility names and cannot switch the old application
back on. Qdrant and local generative model files are not required by the agentic chat path.
The model identifier must be available to your provider account. No live provider
availability is implied by the default value. `python scripts/check_groq_model.py`
is an optional live, synthetic connectivity probe that performs no business actions.

## What each role does

| Role | Default workflow |
|---|---|
| Super admin | Creates the company and owner, publishes company/rule configuration, reads permitted records, manages permitted offers/employment |
| Owner | Activates access, invites HR, reviews permitted accounts/requests, manages permitted offers/employment |
| HR | Creates employees or imports a workbook, reviews documents and name checks, reviews onboarding, manages offers and employment |
| Employee | Sees own record/checklist, uploads documents, requests corrections, submits onboarding, downloads published own offers and uploads signed copies |

Permissions come from the published catalog and are checked again by the server.
Changing a name never grants a role. Company boundaries and employee self-access are
checked before records or files are returned. Custom configuration can change the
allowed actions; the task menu uses the current action schemas.

## The actual request workflow

1. Authentication resolves the account and current company. Temporary-password users
   must change their password. Revoked or offboarded sessions cannot execute actions.
2. A text turn enters `/api/conversations/{id}/turn`. Its schema accepts only `text`;
   old chat action envelopes are rejected.
3. The conversation repository acquires a lease for that private thread. The agent
   receives a bounded recent history, current actor, catalog version, allowed actions,
   and any pending proposal. Older conversation pages are stored separately.
4. The model asks for typed tools: schema description, employee/account search,
   structured queries, saved onboarding/offer/request facts, configuration preview,
   spreadsheet opening, or an action proposal. It cannot submit SQL.
5. Write tools validate arguments, target permissions, current versions and affected
   records. They return a proposal; they do not perform the business change.
6. The user confirms or cancels. Confirmation is bound to the actor, company, catalog
   version and pending plan. Stale records or changed policy require a fresh preview.
7. The engine executes the validated plan, records its result, and releases queued
   jobs after successful completion. Delivery status is tracked separately from saved
   business data. A completed confirmation is not executed again.
8. The UI displays the result and refreshes saved facts. Role/company/configuration
   changes invalidate pending conversational context. Provider failure returns an
   unavailable response and does not invoke an old planner.

The same confirmation pipeline serves chat proposals and task forms. A form is useful
when an exact employee ID, file, date, or structured offer term is needed.

## Function map

| File / function | Responsibility |
|---|---|
| `app/main.py:create_app` | Validates settings, initializes storage and schemas, bootstraps accounts, starts delivery/context jobs, mounts agent/auth routes |
| `app/api/conversations.py` | Private conversation list/read/page/turn endpoints |
| `app/services/agent_entry.py` | Sole entry to the Python agent loop |
| `app/agent/loop.py:run` | Bounded reasoning/tool loop, current context, pending plan state and trace |
| `app/agent/client.py:LLMClient.complete` | HTTPS provider call, timeout, token and tool-step budgets |
| `app/agent/tools.py:invoke` | Dispatches typed read/proposal tools |
| `app/engine/catalog.py:current, describe` | Loads published company metadata and permitted schemas |
| `app/engine/policy.py:authorize` | Compiled permission, target and tenant checks |
| `app/engine/query.py:compile_query` | Parameterized, catalog-limited employee/account queries |
| `app/engine/readers.py:read` | Scoped onboarding, offer and request facts for the planner |
| `app/engine/actions.py:propose, confirm, cancel` | Shared review, version checks, execution, replay protection and compensation |
| `app/engine/setup.py` | Creates company and owner, seeds catalog, queues invitation |
| `app/engine/accounts.py` | Role invitations, resend, account contact edits, optional Google unlink |
| `app/engine/modules.py` | Employee CRUD, company/configuration and workflow registry actions |
| `app/engine/records.py` | OCR attachment/correction/audit, name reviews, workbook import, employee requests |
| `app/engine/domain.py` | Offer generation/transitions/signed staging, onboarding review and employment actions |
| `app/engine/configuration.py` | Compiles, previews and publishes company/rule Markdown configuration |
| `app/engine/views.py` | Scoped spreadsheet pages and CSV/XLSX exports |
| `app/engine/jobs.py` | Persistent delivery queue, idempotency and leases |
| `app/engine/storage.py:initialize` | V2 tables and preservation migration from known incompatible layouts |
| `app/services/offer_letters.py` | Offer terms, DOCX/PDF rendering and file/state rules |
| `app/extraction/pipeline.py:DocumentPipeline` | File classification and configured OCR processing |
| `frontend/src/AgentWorkspace.jsx` | Session, chat, tasks, checklist, offers and invitation activation |
| `frontend/src/ConfigStudio.jsx` | Configuration editor and generic proposal/result cards |

## Business workflows

**Employee and documents.** HR creates an employee through `employee.create`, or stages
XLS/XLSX through `/api/agent/attachments` and confirms `employee.bulk_create`. Invalid
or duplicate rows are shown before import. Document uploads are staged, then attached
only after confirmation. OCR fields, original bytes and document history are retained.
Corrections and HR name decisions are separate actions. A matching OCR name is not
proof of identity. Required evidence comes from the current company catalog.

**Submission and review.** Employees submit when required fields/documents and name
checks are satisfied. HR can approve, reopen for corrections, or offboard. Archiving revokes access; restoring an archived record returns it to draft and pending verification. Employment
activation is a separate controlled state; receiving a signed offer alone cannot
activate an account. Employee requests remain pending until the authorized reviewer
accepts or rejects them.

**Offers.** Staff select an employee and supply validated offer terms. Generation
requires the company address, owner and HR signatory. The confirmed draft produces
versioned files. Sending requires explicit legal-review acknowledgement and queues
delivery. Employees see published own offers, download files, and stage a signed
copy bound to its offer revision. Staff verification is separate. Expired, withdrawn,
stale and invalid transitions are rejected. Uncertain delivery is recorded for
mailbox review rather than automatically sending another copy.

**Configuration.** Super admin edits company and rule Markdown, previews compiler
errors and affected records, and confirms a publish. Stable field identifiers retain
stored values when labels change. Archived fields are hidden rather than silently
removed. The next request uses the new catalog version.

## Existing database and verification

The startup fix handles the known Antigravity layouts, including jobs that used
`run_after` instead of `available`. It preserves incompatible tables under
`aido_legacy_v2_*` and records migration details. Core employee/account/document data
is retained. Old queue entries and old configuration are preserved for review, not
automatically replayed into the new runtime. Unknown incompatible layouts stop the
migration transaction instead of guessing. Repeated initialization is tested.

Active tests live in `tests/`. Historical V1 source and route-contract tests are
retained under `verification/legacy-v1` in the development repository, outside normal
test discovery and outside the delivery ZIP. Engine tests were moved to pure V2
fixtures rather than calling the removed chat setup.

Run backend checks with Python 3.12 and test dependencies (`pytest`, `pytest-timeout`,
`mongomock`, `hypothesis`, `xlwt`). Run `RUN_LOCAL_POSTGRES=1 pytest -q` with the optional pgserver package for full database checks, or `pytest -q` without it. For local real PostgreSQL migration
checks, additionally install `pgserver` and run `RUN_LOCAL_POSTGRES=1 pytest -q`.
Run `cd frontend && npm test && npm run build` for UI checks.

Tests use synthetic users and mocked cloud HTTP. They verify real auth, SQL and action
handlers, including denied access, stale plans, cancellation, repeated confirmation,
failed multi-step compensation, large exports, configuration edits, files and offers.
They do not establish live Groq, Gmail, Google OAuth or cloud OCR connectivity. Use
fresh private environment credentials in your deployment; no key is bundled.

Current package verification is recorded in VALIDATION.md.
