# Behavior ledger

| Working scenario | Existing assurance | V2 proof required |
|---|---|---|
| Role/tenant/identity | authoritative_workflow, company_roleplays | Compiled policy equivalence and scoped tools |
| Confirm/cancel/stale/history | roleplay_regressions, cleanup_characterization | SQL actor/tenant/role/hash/version binding |
| Config/company rename | beginner_policy, v2_company_config | Default seed equivalence; archive/rollback |
| HR/employee invite | groq_provider, company_roleplays | Registered existing handlers; mocked mail |
| OCR/upload/review | guided_onboarding, security_and_ocr | Preserve APIs and OCR output |
| Offers/employment/OAuth | v2_offers, v2_employment, v2_google_login | Retained services behind registry |
| Sheets | v2_sheets | Shared query/masks/export definitions |
| Messy/multi-step requests | Roleplay captures | Fake LLM replay and shadow states |

Missing shadow scenarios never count as passes. Results are recorded in verification/.

## Experimental implementation checkpoint

| Scenario | V2 assurance | Old/new state status |
|---|---|---|
| Current default field/document/state seed | test_seed_matches_current_default_and_two_md_roundtrip | Match for seeded metadata |
| Account read/update permissions | test_policy_equivalence_matrix | Exhaustive fixture role/target/read/write decision match |
| Employee self scope / tenant SQL / injected values | test_query_scope_injection_and_masks; generated query property | V2 scoped; broader legacy chat not shadowed |
| Account name + phone correction | test_account_correction_final_state_matches_legacy | Primary SQL state matches, side effects not fully compared |
| Confirm/cancel/replay/stale account | test_action_binding_stale_versions_cancel_and_replay | V2 proven, full old/new transcript pending |
| Dependent create → start workflow | test_dependent_create_and_workflow_are_confirmed_once | V2 SQL IDs and replay proven |
| Partial bundle failure | test_saga_compensates_created_employee_and_cancels_delivery | V2 stop/compensation proven; crash recovery pending |
| Save succeeds / model summary fails | test_confirmed_write_keeps_truthful_result_when_summary_model_fails | Authoritative result retained |
| Archive/relabel/restore | test_config_archive_restore_and_stable_phone_rename; 1,000-edit sequence | Values retained; legacy surfaces still unported |
| Catalog account fields after publish | test_publishing_preserves_account_catalog_visibility | V2 proven |
| Scoped 50k export / formula input | test_fifty_thousand_rows_export_and_column_archive | V2 API/grid/export share active columns |
| Workflow other-employee access | test_employee_cannot_advance_someone_elses_workflow | Denied before transition |
| Custom role / CSRF / token owner | test_agent_v2_api.py | V2 auth compiled; old endpoints deliberately unchanged |
| Job replay/retry/plan cancellation | test_outbox_is_idempotent_retries_and_waits_for_bundle | V2 outbox proven; external mail exactly-once not claimed |
| Activated invitation retry | test_invitation_retry_cannot_reset_an_activated_accounts_password | Password unchanged; no mail |
| Google invitation creation | test_google_invitation_uses_existing_claim_service_without_job_secrets | Claim service reused; full Google lifecycle pending |
| Document upload/review; complete offers/employment; initial owner | Retained existing tests | No complete V2 shadow proof; old default retained |
| 1,000 full onboarding workflow replays / real-browser acceptance | Not completed | Gate open; read-only golden after each edit is narrower |

`verification/shadow.json` is intentionally incomplete. Never interpret absence of a
scenario as a passing comparison. The implementation commit updates these records
with its source/tests; resolve its hash with `git log -- app/engine/actions.py`.

Concurrent first access is separately characterized by
`test_concurrent_first_access_seeds_one_catalog_version`: twelve calls across six
workers produce one immutable initial version, with no duplicate seed records.

`test_ui_confirmation_is_reconciled_before_the_next_model_turn` proves that a
confirmation through the generic endpoint is reflected in the following model
context: no stale pending token, the actual completed result, and no old proposal
history reintroduced as current task state.
