# Beginner questions and policy corrections

This patch applies over the AI.DO verified-onboarding rebuild. Extract at repository root, replace matching files, commit, push and redeploy Render. It has not been deployed automatically.

No environment-variable, database-schema or API-key changes. No purge is needed. Existing private chat history remains.

Try as owner:
- What is the company name?
- Who am I?
- Can I change my company name?
- Who is allowed to rename the company?
- What does HR do here?

Try as super admin:
- Can I change the company name?
- Can you change the company name?
- What do you need from me?
- I don't know.
- What is the company name?
- [provide a new name]
- Cancel, or review and confirm the precise proposal.

Identity, common company-name and permission questions do not need Groq. Company/task facts are not rewritten by a second model response. The model still plans general free-text operations using typed tools; unusual paraphrases may still require model availability. No Qwen weights were retrained.

An explicit incomplete rename creates only a missing-name task. A subsequent name becomes a review proposal, never an immediate update. Questions preserve that task. An existing unrelated confirmation is not silently replaced by a new incomplete rename request. Indecision and cancellation do not become company names.

See LIVE_ROLEPLAY_REPORT.md for the actual deployed-app observations and their limits. Credentials and session tokens are excluded. Live testing was limited by Groq rate limits; broader regression checks use mocked services with external HTTP blocked.

The patch does not resolve the older 24 legacy full-suite failures documented in VALIDATION.md. Its current acceptance results are reported separately in the live role-play report.
