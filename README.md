# AI.DO Agentic — Full Python + React application

This is the full application, replacing the incomplete compact Python/React package. It retains the older application's feature modules and tests, with Python as the agent pipeline and React/JavaScript as the frontend. Node is used to build the frontend; the application server runs Python.

## Included functionality

| Function | Implementation |
| --- | --- |
| Company setup, owner/HR/employee invitations and activation | Auth, account actions, reviewed setup and delivery queue |
| Passwords, sessions, tenant isolation and role permissions | Server-side authentication and published policy |
| Employee create, update, archive, restore and offboarding | Versioned actions; archived data retained |
| Chat history and pending changes | Private MongoDB conversations with leases and older pages |
| Agent planning | Model-selected typed tools; shared reviewed action execution |
| Local OCR | Tesseract, document classification, extraction and correction |
| Optional cloud OCR | Google Vision adapter |
| Document consistency and name checks | Document audit, HR name review and evidence preview |
| Excel bulk onboarding | XLS/XLSX staging, rejected-row details and confirmed import |
| Master workbook | One current Excel download across saved employees, with permitted extracted fields |
| Employee sheets | Catalog-driven views, pagination, CSV and XLSX downloads |
| Company configuration studio | Fields, documents, workflows, views, previews, publication and Undo |
| Employee correction requests | Scoped requests, decisions and confirmed application |
| Offers | DOCX/PDF drafts, review, queued delivery, signed-copy staging and HR verification |
| Employment state and workflow tasks | Versioned transitions, reporting structure and due tasks |
| Optional business memory/search | Local embeddings, Qdrant, scoped results and retry worker |
| Older database upgrades | Existing SQLite/PostgreSQL preservation migrations and regression checks |
| Email and optional Google sign-in | Gmail OAuth delivery; Google OIDC/PKCE adapters |

The built React frontend is included. Existing internal table names, API module names and feature flags containing `v2` are retained for compatibility; the product is called **AI.DO Agentic**.

## Quick start with Docker

Use Python 3.12+ for the setup helper and Docker Compose for the application:

```bash
python scripts/init_env.py --email your@email.com
```

Open `.env` privately. It contains generated administrator and database passwords. Set `LLM_API_KEY` and an available tool-calling `LLM_MODEL`. Configure Gmail delivery credentials before inviting real users. Then:

```bash
docker compose up --build -d
```

Open http://127.0.0.1:8000 and sign in using SUPER_ADMIN_EMAIL/SUPER_ADMIN_PASSWORD. Set up the company, review and confirm the owner invitation, then continue through owner → HR → employee.

Compose starts Python, PostgreSQL and MongoDB with persistent volumes. Database ports are not exposed to the host. This local deployment uses APP_ENV=demo; for public hosting use HTTPS, the actual APP_URL/TRUSTED_HOSTS, APP_ENV=production and your persistent database settings. The Compose file deliberately uses its own PostgreSQL/MongoDB services. To use existing hosted databases, deploy the image with your existing environment rather than this local Compose topology.

## Local Python development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.lock
python scripts/init_env.py --email your@email.com
python run.py
```

On Windows activate `.venv\Scripts\activate` instead. Install Tesseract with English language data. Set TESSERACT_PATH if it is not on PATH. For a demo, SQL storage can use the configured SQLite path; MongoDB still needs to be available for private conversations. For hosted production, configure DATABASE_URL with PostgreSQL.

The ZIP already contains the React build. To edit/rebuild it:

```bash
cd frontend
npm ci
npm run build
cd ..
```

The Python application serves `app/static/react`. Use the production build for same-origin local testing; this avoids cross-port cookie/origin setup during development.

## What was simplified

The model interprets requests and chooses tools. Python executes the bounded pipeline, validates typed calls, gets current facts, and returns proposals/results. The loop has no SQL, keyword intent matching or company-specific workflow branches.

| Configuration | Purpose |
| --- | --- |
| `config/agent.md` | Editable agent instructions |
| `config/agent-runtime.json` | History, token/call/time limits and provider-specific options |
| `config/tool-schemas.json` | Tool transport schemas |
| `config/company-defaults.json` | Default company field/document/stage configuration |
| `config/catalog-policy.json` | Seed policy for new companies |
| `config/access-policy.json` | Default account/invitation role mappings |
| `config/configuration-vocabulary.json` | Configuration grammar labels and aliases |
| `config/excel-columns.json` | Workbook header aliases |
| `config/offer-transitions.json` | Supported offer transition map |

Published company settings remain versioned in the database and editable in the configuration studio. Editing seed files does not silently replace existing company policy; publish changes through the studio. Deployment files require a restart. New arbitrary operations still require an installed Python tool adapter. File parsing, calculations, permissions, validation, transactional execution and audit remain ordinary Python code.

LLM_BASE_URL/LLM_API_KEY/LLM_MODEL support an OpenAI-compatible provider. Existing GROQ_BASE_URL/GROQ_API_KEY/GROQ_MODEL values also work. No fixed model identifier is assumed. For a provider requiring additional request options, set `provider_options` in agent-runtime.json. For loopback local inference, set `allow_local_http` to true and use a localhost/127.0.0.1 endpoint plus that server's configured key (or its required dummy key).

## Optional integrations and memory

- Gmail: set INVITE_FROM, GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET and GMAIL_REFRESH_TOKEN. Invitations and offers use tracked delivery jobs. Saved business actions and delivery status are distinct.
- Google sign-in: enable FEATURE_GOOGLE_LOGIN and configure GOOGLE_CLIENT_ID/GOOGLE_CLIENT_SECRET plus the exact HTTPS GOOGLE_REDIRECT_URI.
- Google Vision: set DOCUMENT_MODE=google_vision and GOOGLE_VISION_API_KEY.
- Qdrant business context: download the pinned local encoder with `python scripts/fetch_memory_model.py model/memory`. For local Docker, set QDRANT_URL=http://qdrant:6333 in `.env`, then run `docker compose --profile memory up --build -d`. The image includes the downloaded encoder. The context worker refreshes the role-filtered index; use `python scripts/reindex_context.py` for an explicit backfill outside Docker. Chat can discover context through search_context and always reads current facts from SQL.

Core records, configuration, onboarding and exports work without Qdrant. Memory model files are downloaded explicitly rather than bundling an unverified binary. Provider credentials and account-specific connectivity are not included.

## Upgrade and validation

Back up the existing database and retain existing .env values before replacing application source. First test the upgrade on a database copy. Keep APP_SECRET, MongoDB collection/database and existing credentials stable. The known older full application's database layouts are handled by the retained preservation migrations. Unknown incompatible layouts stop rather than guessing. The compact package has a different schema: do not point this application directly at a compact-package SQLite database.

See `docs/VALIDATION.md` for this package's actual test results and `docs/FEATURE_PARITY.md` for feature-to-test evidence. No live cloud connectivity or Docker image execution is implied by unit/integration tests.
