# Historical release note: START_HERE.md

Historical instructions retained for reference. These may describe superseded behavior; use current README and docs/DEPLOYMENT.md for deployment.

# Staging rebuild — Groq + Google Vision

This is a full source build. Use a new Git branch or preserve a copy of your existing branch, extract these files at the repository root, and keep your actual .env and cloud credentials. No production database or cloud service was altered during preparation.

Read README.md, docs/DEPLOYMENT.md and docs/VALIDATION.md before deployment. Do not purge merely to install this build. Names and identity now read SQL; role checks apply before changes; vectors use a transactional committed-write queue and role-filtered views. No salary/payroll features were added.

57 current acceptance tests and the React production build passed. The exploratory full suite still has 24 legacy failures; see docs/VALIDATION.md. Live PostgreSQL, Groq, Gmail, OCR and browser layout were not verified. Native PostgreSQL RLS is NOT enabled by this release.

Keep CHAT_PROVIDER=groq and your existing Groq, database, Gmail and Google Vision environment values. QDRANT_CONTEXT_COLLECTION defaults to aido_business_context_v2. The Dockerfile omits local chat-model weights.

Rule matrix: docs/rules/ROLE_RULES.md
Architecture/privacy: docs/rules/DATA_CONTEXT_RULES.md and docs/ARCHITECTURE.md
Role plays: docs/ROLEPLAYS.md
