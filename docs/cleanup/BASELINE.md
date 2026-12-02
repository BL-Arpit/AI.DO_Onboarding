# Baseline at 3431b9c

Exact source: RBAC-groq, 3431b9c037e63b3ff3c6393389cffbb16b7f57f4.

Command: `python -m pytest -q -p no:cacheprovider -rA`. The `-rA` option records every test result.

118 passed; 25 failed. Full output: `/tmp/baseline.txt`.

| File | Passed | Failed |
|---|---:|---:|
| tests/test_application.py | 3 | 5 |
| tests/test_authoritative_workflow.py | 10 | 0 |
| tests/test_beginner_policy.py | 19 | 0 |
| tests/test_company_identity.py | 6 | 0 |
| tests/test_company_roleplays.py | 5 | 0 |
| tests/test_context_workflow.py | 4 | 2 |
| tests/test_contextual_planner.py | 6 | 0 |
| tests/test_conversation_workspace.py | 0 | 4 |
| tests/test_conversational_model.py | 6 | 0 |
| tests/test_customer_workspace.py | 2 | 1 |
| tests/test_data_reset.py | 4 | 0 |
| tests/test_employee_search.py | 0 | 1 |
| tests/test_excel.py | 1 | 2 |
| tests/test_google_vision_ocr.py | 1 | 0 |
| tests/test_groq_provider.py | 12 | 0 |
| tests/test_guided_onboarding.py | 8 | 0 |
| tests/test_hr_directory.py | 2 | 0 |
| tests/test_name_matching.py | 11 | 0 |
| tests/test_onboarding.py | 0 | 1 |
| tests/test_providers.py | 4 | 3 |
| tests/test_security_and_ocr.py | 6 | 5 |
| tests/test_server_setup.py | 2 | 0 |
| tests/test_smollm_agent.py | 6 | 0 |
| tests/test_week2.py | 0 | 1 |

Ruff: 70 findings (41 I001, 22 E402, 6 F401, 1 E731). Vulture >=80: 1 finding.

No Docker executable is installed in this environment.

## Originally failing tests: classification and preservation

All 25 old tests are retained unchanged. No assertion is weakened and no failure is hidden by xfail/skip. Category A means an unmounted-route dependency; category B means another mismatch. Existing live regression coverage and the added characterization tests provide the indicated replacement intent; exact old contracts are deliberately not restored.

| Test | Category / cause | Live intent coverage / disposition |
|---|---|---|
| application::chat_crud_is_previewed_and_confirmed | A: /api/chat 404 | New native draft/confirm/cancel; existing roleplays update/offboard; retain old test |
| application::direct_crud_and_stale_versions | A: /api/employees 404 | Existing authoritative workflow/roleplays exercise live employee mutations and revision checks; retain |
| application::login_session_and_csrf | A: unmounted employee route used for CSRF | New live auth/assets test checks mounted conversation CSRF, logout and 401; retain |
| application::scoped_confirmations | A: /api/chat 404 | Existing private conversation ownership and server confirmation tests; retain |
| application::upload_from_chat_prefills_and_asks_for_missing_fields | A: old attachments route | New live document-upload/checklist test; pre-employee upload is not live employee onboarding semantics, retain |
| context_workflow::provider_context_and_follow_up | A: /api/chat 404 | Native transport draft continuation in test_groq_provider and new role matrix; retain |
| context_workflow::unreadable_documents_count_after_upload_and_blank_review | A: old attachment route | Live document tests and guided onboarding enforce current validation; blank review semantics differ, retain |
| conversation_workspace::pending_hr_name_correction_and_model_chat | B: patches removed interpret symbol | Existing authoritative HR name correction and native Groq transport; retain |
| conversation_workspace::employee_draft_name_correction | B: owner cannot add employee, 403 | New HR draft characterization; owner denial pinned; retain |
| conversation_workspace::add_prompt_prefills_inline_draft_before_employee_creation | B: fixture logs in as owner, 403 | New HR draft/confirm test with real SQL; retain |
| conversation_workspace::valid_prompt_opens_prefilled_card | B: owner role, 403 | New HR draft and owner denial; retain |
| customer_workspace::customer_setup_isolation_and_query | B: owner requests super-admin-only configuration; 403 response has no messages | Existing company-roleplays and authoritative company registration; retain |
| employee_search::directory_rechecks_index_results_and_requires_staff | B: index_employee delegates new index; test stubs old _client | Existing authoritative context-index ACL/signature/outbox tests; retain |
| excel::import_preview_atomic_commit_and_master | A: /api/imports 404 | Live bulk-import/export routes exist; exact legacy preview protocol not ported; retain |
| excel::failed_batch_rolls_back_every_row | A: missing import_id from 404 | Live bulk path differs; old atomic preview contract not proven equivalent; retain |
| onboarding::invitation_submission_review_and_offboarding | B: employee PUT /me now denies direct changes; missing status in error | New upload/review and existing correction-request/offboard roleplays; retain |
| providers::bad_model_output_never_executes_sql | A: /api/chat 404 | Native invalid-tool characterization and existing Groq validation tests; retain |
| providers::model_cannot_confirm_its_own_delete | A: /api/chat 404 | Native tool allowlist plus server-confirmation tests; retain |
| providers::timeout_is_safe_and_does_not_fall_back | A: /api/chat 404 | Existing Groq failure-status tests pin current 503/429 contract, not old 504; retain |
| security_and_ocr::password_change_revokes_all_sessions | A: uses unmounted employee route for 401 | Existing live password activation/session tests plus live auth characterization; retain |
| security_and_ocr::expired_preview_rejected | A: old pending_id missing after 404 | Existing live confirmation revision/lease coverage; old expiry protocol not ported; retain |
| security_and_ocr::mutation_scope_rejects_other_user | B: positional users INSERT has 5 values for 10 columns | Existing company isolation and private conversation tests; retain |
| security_and_ocr::body_limit_and_bad_upload_do_not_create_employee | A: old attachments route 404 | Live upload type/validation tests; exact body-limit intent remains proposed for additional coverage; retain |
| security_and_ocr::chunked_json_body_is_bounded | A: /api/chat 404 | Exact live chunked-body transport coverage not yet ported; retain |
| week2::invitation_submission_review_and_offboarding | A: /api/week2 unmounted | Existing live company roleplays + new upload/review; retain |

This matrix explicitly records gaps; it does not claim all legacy assertions have equivalent live replacements. Legacy Python modules needed by retained tests cannot be deleted under the requested gate until those remaining intent gaps are ported and reviewed.
