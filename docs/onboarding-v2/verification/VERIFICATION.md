# Verification — onboarding v2 with offers

Commit: `37172ed1b376e13d7e7890d8e3b2c24b0b385683`. Full source, including the rebuilt React assets, is included. No deployment or live mail was performed. UMANG remains unfinished and disabled.

Python: **306 passed, 25 failed** versus baseline **190 passed, 25 failed**. All original passes remain passing; no new failures. The 25 legacy failures remain unchanged and have not been skipped, removed or weakened. Full test output is included beside this report.

React: 5 interaction tests passed; production Vite build passed. Flags-off OpenAPI matches the characterization snapshot exactly. Root and every current built JS/CSS asset return 200 in the FastAPI test client. Authentication is required for offers; UMANG stays off. New offer Python modules pass targeted Ruff; repository-wide existing lint findings are retained in ruff.txt. Vulture output is included.

Offer coverage includes both generated formats, fixed terms, actor-bound one-use confirmations, stale versions, cross-tenant/self scoping, signed upload format limits, cancellation, no activation until human verification, Gmail failure/success, ambiguous-delivery recovery and replacement offer versioning. A Google linking continuation test preserves Strict session cookies across the cross-site OAuth return.

Not verified: Docker executable is unavailable; live cloud PostgreSQL, Google OAuth, Gmail and real browser visual layout were not exercised. Browser installation was blocked by the execution network. React interactions were tested under jsdom. Review generated offer text and font support before real use; file checks are not malware scanning or cryptographic signature verification. Automatic expiry marks are not background scheduled; expiry is checked before affected operations.

Use `docs/onboarding-v2/DEPLOY_AND_USE.md` before enabling flags. Existing environment credentials remain necessary. Source contains no user credentials/API secrets and no database exports.

## Per-file comparison

| Test file | Baseline passed | Baseline failed | Final passed | Final failed |
|---|---:|---:|---:|---:|
| tests/test_application.py | 3 | 5 | 3 | 5 |
| tests/test_authoritative_workflow.py | 10 | 0 | 10 | 0 |
| tests/test_beginner_policy.py | 19 | 0 | 19 | 0 |
| tests/test_cleanup_characterization.py | 71 | 0 | 71 | 0 |
| tests/test_cleanup_config.py | 1 | 0 | 1 | 0 |
| tests/test_company_identity.py | 6 | 0 | 6 | 0 |
| tests/test_company_roleplays.py | 5 | 0 | 5 | 0 |
| tests/test_context_workflow.py | 4 | 2 | 4 | 2 |
| tests/test_contextual_planner.py | 6 | 0 | 6 | 0 |
| tests/test_conversation_workspace.py | 0 | 4 | 0 | 4 |
| tests/test_conversational_model.py | 6 | 0 | 6 | 0 |
| tests/test_customer_workspace.py | 2 | 1 | 2 | 1 |
| tests/test_data_reset.py | 4 | 0 | 4 | 0 |
| tests/test_employee_search.py | 0 | 1 | 0 | 1 |
| tests/test_excel.py | 1 | 2 | 1 | 2 |
| tests/test_google_vision_ocr.py | 1 | 0 | 1 | 0 |
| tests/test_groq_provider.py | 12 | 0 | 12 | 0 |
| tests/test_guided_onboarding.py | 8 | 0 | 8 | 0 |
| tests/test_hr_directory.py | 2 | 0 | 2 | 0 |
| tests/test_name_matching.py | 11 | 0 | 11 | 0 |
| tests/test_onboarding.py | 0 | 1 | 0 | 1 |
| tests/test_providers.py | 4 | 3 | 4 | 3 |
| tests/test_security_and_ocr.py | 6 | 5 | 6 | 5 |
| tests/test_server_setup.py | 2 | 0 | 2 | 0 |
| tests/test_smollm_agent.py | 6 | 0 | 6 | 0 |
| tests/test_v2_characterization.py | 0 | 0 | 2 | 0 |
| tests/test_v2_company_config.py | 0 | 0 | 10 | 0 |
| tests/test_v2_employment.py | 0 | 0 | 56 | 0 |
| tests/test_v2_google_login.py | 0 | 0 | 33 | 0 |
| tests/test_v2_offers.py | 0 | 0 | 10 | 0 |
| tests/test_v2_sheets.py | 0 | 0 | 5 | 0 |
| tests/test_week2.py | 0 | 1 | 0 | 1 |

## Existing failing tests

- `tests/test_application.py::test_chat_crud_is_previewed_and_confirmed` — unchanged legacy failure; see baseline/full logs.
- `tests/test_application.py::test_direct_crud_and_stale_versions` — unchanged legacy failure; see baseline/full logs.
- `tests/test_application.py::test_login_session_and_csrf` — unchanged legacy failure; see baseline/full logs.
- `tests/test_application.py::test_scoped_confirmations` — unchanged legacy failure; see baseline/full logs.
- `tests/test_application.py::test_upload_from_chat_prefills_and_asks_for_missing_fields` — unchanged legacy failure; see baseline/full logs.
- `tests/test_context_workflow.py::test_provider_context_and_follow_up` — unchanged legacy failure; see baseline/full logs.
- `tests/test_context_workflow.py::test_unreadable_documents_count_after_upload_and_blank_review` — unchanged legacy failure; see baseline/full logs.
- `tests/test_conversation_workspace.py::test_add_prompt_prefills_inline_draft_before_employee_creation` — unchanged legacy failure; see baseline/full logs.
- `tests/test_conversation_workspace.py::test_employee_draft_name_correction` — unchanged legacy failure; see baseline/full logs.
- `tests/test_conversation_workspace.py::test_pending_hr_name_correction_and_model_chat` — unchanged legacy failure; see baseline/full logs.
- `tests/test_conversation_workspace.py::test_valid_prompt_opens_prefilled_card` — unchanged legacy failure; see baseline/full logs.
- `tests/test_customer_workspace.py::test_customer_setup_isolation_and_query` — unchanged legacy failure; see baseline/full logs.
- `tests/test_employee_search.py::test_directory_rechecks_index_results_and_requires_staff` — unchanged legacy failure; see baseline/full logs.
- `tests/test_excel.py::test_failed_batch_rolls_back_every_row` — unchanged legacy failure; see baseline/full logs.
- `tests/test_excel.py::test_import_preview_atomic_commit_and_master` — unchanged legacy failure; see baseline/full logs.
- `tests/test_onboarding.py::test_invitation_submission_review_and_offboarding` — unchanged legacy failure; see baseline/full logs.
- `tests/test_providers.py::test_bad_model_output_never_executes_sql` — unchanged legacy failure; see baseline/full logs.
- `tests/test_providers.py::test_model_cannot_confirm_its_own_delete` — unchanged legacy failure; see baseline/full logs.
- `tests/test_providers.py::test_timeout_is_safe_and_does_not_fall_back` — unchanged legacy failure; see baseline/full logs.
- `tests/test_security_and_ocr.py::test_body_limit_and_bad_upload_do_not_create_employee` — unchanged legacy failure; see baseline/full logs.
- `tests/test_security_and_ocr.py::test_chunked_json_body_is_bounded` — unchanged legacy failure; see baseline/full logs.
- `tests/test_security_and_ocr.py::test_expired_preview_rejected` — unchanged legacy failure; see baseline/full logs.
- `tests/test_security_and_ocr.py::test_mutation_scope_rejects_other_user` — unchanged legacy failure; see baseline/full logs.
- `tests/test_security_and_ocr.py::test_password_change_revokes_all_sessions` — unchanged legacy failure; see baseline/full logs.
- `tests/test_week2.py::test_invitation_submission_review_and_offboarding` — unchanged legacy failure; see baseline/full logs.
