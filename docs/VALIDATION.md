# Validation — original UI restoration, 15 December 2026

- The earlier palette, fonts and base CSS rules are retained; scoped plain-layout styles remove the navigation columns. Original React components and fonts are restored; transport and response mapping connect them to the new runtime.
- Frontend: 15 component tests passed; production build passed with local font assets.
- Python: 7 tests passed, including configured Qwen instruct mode, authenticated identity context, API-key rejection, rate limits and output-budget exhaustion. Only synthetic requests/credentials were used.
- JavaScript: 31 tests passed with the real Python bridge enabled; 1 optional PostgreSQL check skipped in the current run. Existing SQLite/native-policy regression checks pass. Earlier PostgreSQL compatibility checks are retained as historical validation, not a live-database check for this update.
- Added an HTTP test for original UI login/session, schema, conversation, authenticated identity, reviewed employee creation, settings preview, native tool identity, and manual offer delivery without enqueuing an email.
- All prior native database adapters and policy schema compatibility are retained. No production database was accessed.
- Python still contains no database, OCR, onboarding business handlers or arbitrary SQL. Qwen-specific request settings are data in runtime.json, not an application rewrite.

The supplied private environment file was inspected only for configuration; it is not packaged or sent to a model. Its provider is Groq and the model ID is preserved. Groq documents this model and its instruct-mode setting at https://console.groq.com/docs/model/qwen/qwen3.8-27b . The observed generic interruption could have multiple underlying causes; no live provider error/status was supplied and the user's live account was not tested. The update reports specific sanitized error categories instead of claiming the connection is verified.

Docker is unavailable here; images were not built or run. React tests use jsdom, not visual browser acceptance. Original UI raw prose authoring and policy-edit publication require further runtime support; unsupported edits fail explicitly. Guided settings and supported reviewed tasks use the existing interpreter.

## Plain-message display update

Frontend suite: 19 tests passed; production build passed. Four new tests cover bold Markdown in existing answers, preservation of punctuation/email/arithmetic, plain link/code display and safe literal HTML text. The formatter is applied only to assistant messages; it does not generate HTML or change user text. The model instruction requests natural plain prose without identity templates. Navigation is now removed as requested: no sidebar, drawer or history list; a bottom Sign out control remains. Backend and database code are unchanged by this update.

Plain-layout validation: 19 frontend tests and production build pass. The updated workspace test verifies navigation is absent and the bottom Sign out action uses the authenticated CSRF-protected logout endpoint. Backend and stored conversation data are unchanged.
