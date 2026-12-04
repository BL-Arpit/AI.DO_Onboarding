# rbac-config — conversation and offer workflow fixes

The original evidence is retained in REPORT.md and AI_DO_rbac_config_roleplay_evidence.zip. This document describes the subsequent implementation. Changes are local on rbac-config; they have not been deployed or pushed.

## Why the errors compounded

The application had several independent intent paths. The fix therefore changes shared state handling and backend validation, rather than relying only on a longer model prompt. Cancellation depended on exact words, so a natural negative phrase could fall through into another intent. Pending proposals and old task details remained available; a later yes could submit the earlier proposal. A model could also see cancelled or provider-blocked attempts in its history, while the offline parser could turn a misspelled command noun into a person’s name. Questions were sometimes handled as missing form values instead of read-only requests.

## Implemented changes

| Area | Change | Evidence / code |
|---|---|---|
| Cancellation | A shared control runs before both model and offline planning. It accepts the recorded negative/polite phrases, checks stale card IDs, and clears pending proposals, drafts, setup, selected target and planner task state. | app/chat/conversation_controls.py; tests/test_roleplay_regressions.py |
| History boundary | Cancellation advances an absolute history cursor. Old messages remain in the audit transcript but cannot supply names or task evidence to later planning. The cursor accounts for archived-page offsets. | app/chat/onboarding_agent.py |
| Provider failures | Failed user/assistant pairs are excluded from subsequent planner evidence. A 429 restores pre-attempt draft state, returns a typed blocked outcome, and displays a wait state rather than a confirmation. The provider Retry-After value is bounded and respected. No automatic write replay is added. | app/api/conversations.py; app/chat/groq_provider.py; frontend/src/main.jsx |
| Typo commands | Known command-prefix typos are normalized without fuzzy matching identities. An offline one-shot company rename now uses the same explicit proposal handler instead of reopening owner setup. `add employe` starts an empty employee draft rather than naming somebody employe. | app/chat/onboarding_agent.py; app/chat/conversation_controls.py |
| Corrections | Explicit draft-field corrections update the intended field and retain company metadata. Empty model-generated contact corrections ask for a field/new value instead of creating a confirmation. | app/chat/administration_agent.py; app/chat/smollm_agent.py |
| Read questions | Identity, document/request status, upload versus submit, compensation permissions and joining-date questions receive grounded explanations. Pending invitation questions explain that confirmation is still required. Owner help uses the actual capability rules. Compound HR/company-name questions acknowledge both topics. | app/chat/conversation_controls.py; app/services/identity.py; app/chat/policy_answers.py |
| Offer navigation | Offer-letter questions explain the workflow and open the actual offer workspace when enabled; they do not generate an offer merely because the user asked a question. | frontend/src/main.jsx |
| Required offer text | Required text and compensation labels are stripped before minimum-length validation. Whitespace-only values cannot reach generation. | app/services/offer_letters.py |
| Unsent offers | Candidate listing and direct file access require successful or recorded manual delivery. Staff retain access to drafts. Unpublished withdrawn drafts remain hidden too. | app/services/offer_letters.py; app/api/offers.py |
| Returned copies | The exact original PDF/DOCX cannot be uploaded as a signed return. This is checked at preview and confirmation. A different file still requires human HR verification; byte inequality is not signature authentication. | app/api/offers.py; app/services/offer_letters.py |

## Deliberately preserved policies and limits

- Zero pay may be valid for an internship; historical joining dates and expiry/joining-date relationships need company policy. Those business rules were not silently changed. Currency still uses the existing three-uppercase-letter rule; an ISO/supported-currency policy remains to be specified.
- Pending employees continue to use the dedicated onboarding/offer flow. Their full-chat access restriction is unchanged.
- Genuine signature verification remains a human HR decision. The unchanged-original check catches the recorded mistake, not every possible forged or unsigned file.
- The application cannot increase Groq account quota. Known read-only questions now avoid a model call, and blocked attempts preserve state and remain distinguishable. A concurrent free-tier workload can still be throttled.
- Existing role, tenant, revision and confirmation checks remain in force. No database migration is required.

## Validation

Final validation:

| Check | Result |
|---|---|
| Full backend suite | **323 passed, 25 failed**; the failing test IDs exactly match the original 25 legacy failures; no new failures or errors |
| Latest roleplay regressions and Super Admin/Owner replay | **8 passed** |
| Offer, employment and regression checks | **74 passed** |
| Provider transport and Retry-After checks | **18 passed** |
| Frontend component checks | **18 passed** |
| Frontend production build and asset-serving check | Passed |
| Focused lint, syntax and whitespace checks | Passed |
| Delivery patch against clean branch base | Applies cleanly |

These runs overlap and their counts must not be added together. Raw outputs are in fix-verification/. The original full-suite baseline had 25 known legacy failures. Tests use real handlers/authentication and isolated SQLite, with Mongo, model transport and mail controlled. Live Qwen has not been rerun after these changes because the temporary credential was removed at the end of the original roleplay.

The new behavior assertions are in tests/test_roleplay_regressions.py. Existing offer tests now assert draft privacy and unchanged-file rejection, and use a visibly annotated synthetic DOCX to test the remaining HR verification flow. The original accidental-submit reproducer now asserts that cancellation prevents submission.

## Verified before/after cancellation

| Turn | Original behavior | Fixed behavior |
|---|---|---|
| Ask HR to change my name | Confirmation pending | Confirmation pending |
| no cancel it | Confirmation stayed pending | Confirmation cleared |
| yes | Earlier request submitted | No request submitted |

Current proof: employee-cancel-fixed-evidence.json; submitted request count after the final yes is zero.
