# Live beginner role-play report

Tested the deployed Render app through its real login and conversation APIs. This was API testing, not visual/browser testing. Temporary credentials were supplied by the user and are not included here.

## Observations

| Role | Question | Observed reply |
|---|---|---|
| super_admin | what is the company name | The company name is Oasis. |
| super_admin | what is my name | Super Admin — super admin at Oasis; [email]. |
| super_admin | who is the owner | Arpit Sahu — owner at Oasis; [email]. |
| super_admin | can I change the company name | The Groq request limit was reached. Please retry shortly. |
| owner | who am i? | Arpit Sahu — owner at Oasis; [email]. |
| owner | what is my name | Arpit Sahu — owner at Oasis; [email]. |
| owner | who is owner | Arpit Sahu — owner at Oasis; [email]. |
| owner | can i change my company name? | I couldn't prepare a verified record lookup or change. No records were changed; please specify the person and action. |
| owner | who is allowed to rename the company | The Groq request limit was reached. Please retry shortly. |

The live owner rename API returned **403 — Super administrator access required**. An intentionally stale revision was used as a second safety guard. The company name and version remained unchanged before/after this permission probe.

This confirms that the database mutation permission was already stricter than some chat answers. The owner’s identity was correct in the live SQL-backed responses. Groq rate limiting prevented a complete live generative-conversation test; the tests stopped rather than repeatedly consuming quota.

## Local fixes prepared after the live test

- Company-name questions read current SQL without Groq or a settings card.
- Permission answers come from server role rules. Owner is not told that company rename is allowed.
- An incomplete super-admin rename saves the missing-name step; supplying the name produces a confirmation proposal.
- Curiosity and identity queries do not consume or replace confirmations.
- Indecision/cancellation do not become company names.
- Authoritative company/task results are no longer rewritten by a second generative call.
- Planner history is bounded to eight short turns; current actor/task data remains authoritative.
- Tests cannot make external HTTP requests; service tests must use explicit mock transports.

## Scope and limits

No company/account data was edited, no invitations were sent and no documents were opened. Test questions were appended to the supplied users’ private chat threads, and temporary test sessions were logged out. The updated code is local and has not been deployed to Render.

Automatic review stopped one regression attempt because a reset-test background worker attempted an unused placeholder HTTPS address. The worker is now disabled in that fixture and real HTTP transports are blocked for the test suite. The placeholder was not used for any live-app test.

The 19 new curiosity tests use real application authentication/SQL with temporary SQLite and mocked Mongo/model services. Broader current acceptance tests are run with external HTTP blocked. The older 24 legacy full-suite failures remain outside this patch; see the existing validation document.

This updates application routing, prompting and policy/state handling. It is not weight fine-tuning or retraining of Qwen.

## Final local validation

76 current acceptance checks passed, including 19 new beginner-policy scenarios. External HTTP was blocked for the regression run. This is not a full-suite or deployed Groq quality certification. No frontend source changes were needed for this patch.
