# Test Suite Guide (`tests/`)

All tests run with `pytest --timeout=20 -q` (and `httpx.MockTransport` blocking real HTTP).

| Test File | What It Tests |
| :--- | :--- |
| [test_agent_v2_characterization.py](file:///d:/AIDO/onboarding/tests/test_agent_v2_characterization.py) | End-to-end `run_agent_v2` tool loop, `propose_change`, and `POST /api/actions/{token}/confirm` using replayable `MockTransport`. |
| [test_policy_equivalence.py](file:///d:/AIDO/onboarding/tests/test_policy_equivalence.py) | Proves `rules.md` compiled `policy_rules` match the exact `role x resource x action` authorization matrix (21 cases). |
| [test_query_compiler.py](file:///d:/AIDO/onboarding/tests/test_query_compiler.py) | Verifies parameterized, tenant-scoped SQL generation in `app/engine/query_compiler.py`. |
| [test_dumb_proof_config.py](file:///d:/AIDO/onboarding/tests/test_dumb_proof_config.py) | Tests `company.md` forgiving parsing, typo/synonym handling, defaults, and catalog compilation (10 cases). |
| [test_application.py](file:///d:/AIDO/onboarding/tests/test_application.py) | Core HTTP app: login, CSRF, direct CRUD, stale row versions, scoped confirmations. |
| [test_customer_workspace.py](file:///d:/AIDO/onboarding/tests/test_customer_workspace.py) | Multi-tenant workspace isolation and customer setup flows. |
| [test_data_reset.py](file:///d:/AIDO/onboarding/tests/test_data_reset.py) | Tenant data reset and clean state restoration. |
| [test_employee_search.py](file:///d:/AIDO/onboarding/tests/test_employee_search.py) | Employee search indexing, ranking, and staff-only directory access. |
| [test_excel.py](file:///d:/AIDO/onboarding/tests/test_excel.py) | Bulk Excel import preview, atomic commit, and rollback on row failure. |
| [test_exploratory_hr_roleplay.py](file:///d:/AIDO/onboarding/tests/test_exploratory_hr_roleplay.py) | HR offer-letter roleplay flow end-to-end. |
| [test_google_vision_ocr.py](file:///d:/AIDO/onboarding/tests/test_google_vision_ocr.py) | Document OCR extraction and mocked Google Vision responses. |
| [test_hr_directory.py](file:///d:/AIDO/onboarding/tests/test_hr_directory.py) | Owner/HR/Employee visibility rules for HR account directory. |
| [test_name_matching.py](file:///d:/AIDO/onboarding/tests/test_name_matching.py) | Fuzzy name matching and duplicate/mismatch detection. |
| [test_onboarding.py](file:///d:/AIDO/onboarding/tests/test_onboarding.py) | Invitation submission, document upload, review, and offboarding. |
| [test_roleplay_employee_exploration.py](file:///d:/AIDO/onboarding/tests/test_roleplay_employee_exploration.py) | Employee self-service exploration and cancel-phrase handling. |
| [test_security_and_ocr.py](file:///d:/AIDO/onboarding/tests/test_security_and_ocr.py) | Password change session revocation, expired previews, mutation scope, body size limits. |
| [test_server_setup.py](file:///d:/AIDO/onboarding/tests/test_server_setup.py) | App startup, health, and environment configuration. |
| [test_swarm_superowner.py](file:///d:/AIDO/onboarding/tests/test_swarm_superowner.py) | Super-admin / owner bootstrap and multi-step setup transcript. |
| [test_v2_characterization.py](file:///d:/AIDO/onboarding/tests/test_v2_characterization.py) | Legacy OpenAPI, session contract, and invite hierarchy invariants. |
| [test_v2_company_config.py](file:///d:/AIDO/onboarding/tests/test_v2_company_config.py) | Company config MD preview, confirm, versioning, and role denial. |
| [test_v2_employment.py](file:///d:/AIDO/onboarding/tests/test_v2_employment.py) | Employment status transitions, pending access, deactivation, and tenant isolation. |
| [test_v2_google_login.py](file:///d:/AIDO/onboarding/tests/test_v2_google_login.py) | Google OAuth PKCE, token claims, account linking/unlinking, and rate limiting. |
| [test_v2_offers.py](file:///d:/AIDO/onboarding/tests/test_v2_offers.py) | Offer letter generation, mocked Gmail delivery, signed upload, and human activation. |
| [test_v2_sheets.py](file:///d:/AIDO/onboarding/tests/test_v2_sheets.py) | Sheet viewer paging, download, cross-tenant recheck, and role masking. |
