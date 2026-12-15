# Validation — 15 December 2026

| Check | Result |
| --- | --- |
| Platform suite, SQLite | 25 passed; optional Python bridge and PostgreSQL checks run separately |
| Real Python bridge + complete generic platform suite with PostgreSQL enabled | 20 passed, zero skipped |
| Existing database compatibility suite, SQLite | 7 passed |
| Existing PostgreSQL compatibility fixture | 6 PostgreSQL checks plus 1 incompatible SQLite schema check passed |
| Python agent suite | 3 passed |
| Python Ruff | Passed |
| React tests | 5 passed |
| React production build | Passed |
| Root combined launcher | Both Python and JavaScript health endpoints passed; shutdown checked |
| Read-only schema preflight | Passed against the existing SQLite fixture |
| Python pipeline boundary | Pipeline file byte-identical to the preceding thin-pipeline runtime |

The compatibility fixtures derive from the original application's SQL schemas and startup additions. Tests exercise original password hashes/IDs, unchanged native table definitions, external native updates visible immediately, confirmed employee create/update, stale and denied writes, documents and raw bytes, employee extracted fields, requests, workflows/tasks, offer PDF/DOCX bytes in the original file tables, and rejection of incompatible schemas before support tables are created. The PostgreSQL fixture retains the original restrictive role constraint.

27 distinct JavaScript test cases passed across the local runs, including the optional real bridge and PostgreSQL checks. Compatibility checks were also repeated with PostgreSQL. No live user database, production credentials, model account, mail account, Google OAuth account or Qdrant service was accessed. Docker is unavailable here, so the images were not built or run; the launch command was smoke-tested directly. React tests use jsdom, not browser acceptance. Unknown source schemas fail preflight rather than being changed automatically.

For deployment, keep the existing DATABASE_URL, use the root Dockerfile, and set DATABASE_LAYOUT=existing. Native business tables remain authoritative; source sessions, pending actions and job queues are not replayed. Existing company settings are translated on initial connection. Native permission and role constraints are preserved and can restrict which recipes are available.
