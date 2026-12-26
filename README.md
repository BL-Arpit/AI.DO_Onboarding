# AI.DO | Python backend

One FastAPI service handles browser requests, sessions, file processing, database work and LangGraph. Tool calls are Python functions. Only the frontend build stage requires Node. There is no Express service, internal HTTP bridge or separate agent process.

## Deploy to Render

Read [Operations](docs/OPERATIONS.md) for deployment, database migration and troubleshooting.
[Application guide](docs/GUIDE.md) covers workspace setup, the API and command dispatch.

Use the root Dockerfile. Clear any Docker command override. Set health check path to /health. Use a staging copy of the existing PostgreSQL database for the first deployment. Keep DATABASE_LAYOUT=existing and DATABASE_URL. Existing mode requires populated AI.DO users and employees tables. It adds aido_py_* support tables and updates native users and employees when reviewed operations are committed. The database role needs table-creation permissions. Sessions are new. Sign in again.

Set APP_URL to the HTTPS service origin or rely on RENDER_EXTERNAL_URL. In Google OAuth allow the exact callback https://YOUR-SERVICE.onrender.com/api/auth/google/callback and provide GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET. See agent/aido/identity/auth.py for account and invitation eligibility. SMTP invitations use a temporary password followed by a mandatory password change. Configure SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD and SMTP_FROM before inviting users. Use a TLS-capable mail server. A failed delivery must be checked manually.

For Ollama supply LLM_PROVIDER=ollama, OLLAMA_MODEL=qwen2.5:7b and OLLAMA_BASE_URL ending in /v1. Set the verified current endpoint directly on Render. Leave OLLAMA_API_KEY unset for a keyless deployment. Never reuse an expired tunnel address. Model requests contain workspace context and may include document content. For Groq set LLM_PROVIDER=groq, GROQ_API_KEY and GROQ_MODEL. No service secret or agent URL is required. TELEMETRY_ENABLED=false disables workflow and request counters.

## Service map

| Python module under agent/ | Responsibility |
|---|---|
| main.py | FastAPI startup, middleware, uploads, review endpoints and React delivery |
| aido/identity/auth.py, aido/identity/accounts.py | Session checks, Google OAuth, account changes and SMTP |
| aido/storage/database.py, aido/storage/repository.py | SQLAlchemy tables, database reflection, record scopes and versions |
| aido/conversation/history.py, aido/conversation/chat.py | Private thread history, per-turn lease and chat response |
| aido/intelligence/pipeline.py, aido/workflows/workflow.py | Run a shared compiled graph with request-local context |
| aido/intelligence/providers.py, aido/intelligence/context_builder.py | Model connection, bounded history and tool selection |
| aido/intelligence/tools.py, aido/identity/policy.py | Tool dispatch, blueprint checks and authorization |
| aido/workflows/operations.py | Preview through rollback, single-use approval and atomic commit |
| aido/files/documents.py | PDF, images, Word and Excel processing |
| aido/observability/telemetry.py | Workflow timing, token estimates and retry counts |

config/first-run.md defines the five company setup sections. config/PROMPTS.md contains system prompts and tool instructions. config/tools.json contains the tool schemas. config/blueprint.json contains role and operation definitions. config/company.json holds the default organization settings. config/runtime.json defines model budgets. frontend/ contains the React client.

## Compatibility boundaries

Test before production. This is a fresh Python implementation. It does not replicate every historical adapter. Existing users and employees use native SQL tables. Other new records and approvals use Python support tables. Existing aido_agent_records views, when present, supply historical records until first change. Older document binaries, job queues, sessions and pending approvals are not migrated. A new private thread can seed up to 60 prior text messages from the existing agent SQL table, MongoDB or legacy SQL in that order. MongoDB is optional. It is not used for new writes. Older archived pages are not imported. Do not run two backend versions against the same production data.

Complex conditional, team and field-level policy rules need review before rollout. Test each role using a database clone. Unrecognized restrictions may block operations. Document OCR handles the first ten PDF pages and local Tesseract. Workbook imports use field keys and support up to 100 rows per approved import. Search is bounded name matching. The previous vector index, Markdown configuration publishing, old signed invitation URLs, advanced reporting/export adapters and background mail retry worker are not implemented. A process restart interrupts an active model turn. SMTP runs after commit and is not retried automatically. Check delivery status before resending.

## Local verification

With Python 3.12, Node 24, Poppler and Tesseract available, run from the repository root in PowerShell.

```powershell
python -m pip install -r agent/requirements.lock pytest
npm --prefix frontend ci
npm --prefix frontend run build
npm --prefix frontend test
$env:PYTHONPATH = "agent"
python -m pytest -q tests
```

For a local smoke test only, set DATABASE_LAYOUT=development, leave DATABASE_URL unset, and set BOOTSTRAP_EMAIL and BOOTSTRAP_PASSWORD before running python -m uvicorn main:app --app-dir agent --port 8000. The first login requires a new password. Use development mode only with disposable SQLite data. Keep secrets out of Git.
