# Validation — restored UI and history, 15 December 2026

| Check | Result |
| --- | --- |
| JavaScript suite with real local PostgreSQL and Python bridge enabled | 40 passed, zero skipped |
| React component suite | 21 passed |
| React production build | Passed |
| Python pipeline/provider tests | 7 passed in preceding run; Python unchanged in this update |
| Native policy-layout compatibility | Retained, regression suite passes |

The restored top controls expose the original screens without a global left sidebar. Sign out remains at the bottom. React tests cover resuming the latest saved chat without a startup create request, switching conversations, prepending older messages, retained results, attachment staging, bottom logout and owner access to the approver invitation form.

History tests cover the original Mongo conversation shape and archived offset pages using a read-only fixture, native pre-Mongo SQL tables, modern SQL history, duplicate timestamps at pagination boundaries, tenant/user isolation, read-only old proposals, continuation without copying source history, and visible Mongo outage warnings. A real local PostgreSQL server verifies SQL history listing and timestamp pagination. The live MongoDB account was not contacted; the Mongo driver was installed and its adapter exercised against a deterministic collection fixture.

The approver regression invites an hr_approver through the owner recipe, submits a complete application, rejects a maker's self-approval, and permits a separate approver to onboard it. Existing native role constraints and policy rules can restrict availability; no live account is created by these tests.

Original business tables and historical Mongo records are not altered by history reading. Only a new continuation header and new messages are written when the user continues an earlier conversation. Old pending actions, leases and confirmation tokens are not reactivated. Sensitive connection details and the uploaded environment file are excluded from the package.

Docker images were not built here. React tests use jsdom rather than visual browser acceptance. Live Render, MongoDB, PostgreSQL, Groq, SMTP/OAuth and Qdrant connections were not accessed. Guided settings work through the existing interpreter; older raw prose authoring and permission-edit publication remain unsupported and reject edits explicitly.
