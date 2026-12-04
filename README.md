# AI.DO Onboarding

Optional onboarding v2 (company Markdown, Google sign-in, spreadsheets and offer letters): [deployment and user guide](docs/onboarding-v2/DEPLOY_AND_USE.md). UMANG is unfinished and disabled. See [offer API](docs/onboarding-v2/OFFER_API.md).

Single-screen React chat, FastAPI services, PostgreSQL records, private Mongo conversations, Google Vision OCR, Gmail invitations and a role-filtered Qdrant business index. Default chat planner: your configured Groq model. No local SmolLM download is required by this Dockerfile.

## Workflow

Super admin registers one company -> confirms -> assigns its one owner -> configures the employee/document schema. Owner appoints HR. HR adds employees individually or by workbook. Employees upload their own accepted documents and submit. HR reviews and approves or returns them for correction. Contact corrections require a permitted administrator or an employee request reviewed by HR.

Names, roles and company membership come from current SQL. Model text and old messages cannot grant roles or execute SQL. Chat writes remain explicit confirmed operations; REST clients must deliberately call authenticated mutation endpoints with the proper revision.

## Rules and architecture

- [Role rules](docs/rules/ROLE_RULES.md)
- [Context/privacy rules and database enforcement boundary](docs/rules/DATA_CONTEXT_RULES.md)
- [Architecture and modules](docs/ARCHITECTURE.md)
- [API](docs/API.md)
- [Deployment and legacy-vector cleanup](docs/DEPLOYMENT.md)
- [Role plays](docs/ROLEPLAYS.md)

No salary/payroll fields were introduced. SQL row/tenant policy is enforced by the application; native PostgreSQL RLS is NOT enabled by this build. See the data rules for that explicit boundary.

## Run/deploy

Use `.env.production.example` as a reference only: preserve your actual credentials and connection strings. See deployment instructions before replacing an existing app. `python run.py` starts the API; Docker builds React and serves it from the same origin. Configure a valid persistent `DATABASE_URL` for production, Mongo and Qdrant connections, Google Vision, Gmail OAuth and Groq credentials.

```bash
python -m pip install -r requirements.lock
python run.py
```

For frontend development/build:

```bash
cd frontend
npm ci
npm run build
```

Existing data is preserved. Startup adds a transactional index queue, migration marker and uniqueness constraints; it does not purge data. A Qdrant failure leaves a retry job while SQL remains authoritative. Old raw chat vectors are unused and can be explicitly deleted with the supplied cleanup command.

## Verification

Current acceptance tests cover real app login/SQL/state, role-specific correction, register-then-owner setup, current identity under model outage, duplicate-name handling, index rollback/retry, stale vector rejection and allowed embedding fields. External email/OCR/model/vector services are simulated. Live Render, live Groq and PostgreSQL deployment were not validated here.
