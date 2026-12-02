# Historical release note: READ_UPDATE.txt

Historical instructions retained for reference. These may describe superseded behavior; use current README and docs/DEPLOYMENT.md for deployment.

Apply over AI_DO_Verified_Onboarding_Rebuild (the build currently used for live testing).

Extract at your repository root and replace matching files. Commit/push to the Render branch and deploy the latest commit.
No environment/API-key/database changes or purge are required. Existing chat history is preserved. This patch has NOT been deployed automatically.

See docs/BEGINNER_POLICY_UPDATE.md and docs/LIVE_ROLEPLAY_REPORT.md.
76 current acceptance checks passed locally, including 19 beginner scenarios. Broader legacy-suite failures remain documented in the original rebuild. Live testing hit Groq rate limits, so general free-form model behavior could not be fully tested online.
No company/account data changed during live testing; no invitations were sent or documents opened. Test questions were appended to the private chat threads. No credentials or session tokens are included.
