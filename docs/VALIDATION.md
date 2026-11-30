# Validation scope

Current acceptance result: **57 passed**. Frontend production build passed.

Current acceptance command:

```bash
python -m pytest tests/test_authoritative_workflow.py tests/test_company_identity.py tests/test_company_roleplays.py tests/test_contextual_planner.py tests/test_groq_provider.py tests/test_smollm_agent.py tests/test_guided_onboarding.py tests/test_data_reset.py -q
```

This exercises authentication, SQL mutations, confirmation/state, role rules, current identity, separate registration/owner assignment, safe vector snapshots, rollback/retry and stale/cross-company index rejection. Services are mocked; SQLite stands in for Postgres. The React production build is checked with `npm run build --prefix frontend`.

The repository also retains old test modules for earlier `/api/chat`, `/api/employees`, CNN/provider and owner-led schema flows. The exploratory full test run reported 97 passed and 24 failed. These tests are not all migrated to the current role/API contract; the complete suite is NOT green. In particular, old employee-directory tests expect the retired legacy Qdrant index; the new business-index behavior is tested separately. Current worker/identity tests were expanded after that exploratory run.

Do not present these results as a production certification. Live PostgreSQL migrations/constraints, real Groq planning quality/rate limits, real Gmail delivery, deployed OCR and browser layout were not exercised in this environment. Existing data must be backed up before a production schema migration. No cloud database reset, legacy-index deletion or live deployment was performed.
