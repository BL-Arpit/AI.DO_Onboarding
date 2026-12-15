# Validation — RBAC-vision UI restoration

Source UI: RBAC-vision, commit 7bcc883878559c8c042ba5e3ad8bbd4bffa973b2. The actual branch was cloned and inspected; the reference checkout remains unchanged.

| Check | Result |
| --- | --- |
| JavaScript suite with real local PostgreSQL and Python bridge enabled | 41 passed, zero skipped |
| Frontend suite | 24 passed, including 3 tests of the active restored entry |
| React production build | Passed |
| Reference stylesheet | Retained exactly as the base of the production stylesheet |
| Python pipeline | Unchanged in this UI update |

Active-entry tests verify the RBAC-vision chat shell, original Onboarding and + controls, bottom Sign out, absence of the account rail and replaced toolbar, natural assistant text, model-dispatched menu actions and protected proposal confirmation without an extra model call. Existing compatibility tests remain in the suite.

The history suite verifies one stable ongoing conversation, original Mongo live/archive history plus earlier runtime SQL messages, no copying of source history, authenticated-user isolation, PostgreSQL pagination including duplicate timestamps, preserved historical proposal safety, and encoded historical IDs through the actual HTTP API. Mongo behavior uses a deterministic collection fixture; the user's live Mongo account was not contacted. Existing approver-invitation and separate-review tests still pass.

A visual browser check was attempted, but the environment's Chromium launcher has no browser binary. No rendered screenshots or visual browser acceptance are claimed. Docker images were not built here. Live Render, PostgreSQL, MongoDB, Groq and mail accounts were not accessed or changed. Production credentials are not included in the package.
