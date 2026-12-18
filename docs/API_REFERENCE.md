# HTTP API

Routes are declared in agent/auth.py (features, sessions, password and Google OAuth), agent/chat.py (conversations, history and chat turns) and agent/main.py (configuration, files, approvals and health). The React client calls them through frontend/src/vision-transport.js. Swagger UI and public OpenAPI routes are disabled.

Use the session cookie and X-CSRF-Token for authenticated POST requests. Login accepts JSON email and password. Use /api/auth/session to obtain csrf_token. For /api/actions/{key}/{verb}, use confirm or cancel with an empty JSON object.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/features` | Google availability |
| POST | `/api/auth/login` | Password login with email and password |
| GET | `/api/auth/session` | Current identity and CSRF token |
| POST | `/api/auth/logout` | Revoke session |
| POST | `/api/auth/password` | Change old_password to new_password |
| GET | `/api/auth/google/start` | Start Google sign-in |
| GET | `/api/auth/google/callback` | Verify state and code, then redirect |
| POST | `/api/conversations` | Find or create a private conversation |
| GET | `/api/conversation-home` | Find or create a private conversation |
| GET | `/api/conversations/{key}` | Read messages with optional cursor |
| POST | `/api/conversations/{key}/turn` | Send text and optional provider |
| GET | `/api/config/history` | Configuration snapshot IDs |
| GET | `/api/proposals/pending` | Pending reviews for current actor |
| GET | `/health` | Process readiness |
| GET | `/api/schema` | Permitted operations and model profiles |
| POST | `/api/uploads` | Stage filename and base64, optionally thread_id |
| GET | `/api/files/{key}` | Download authorized file |
| POST | `/api/proposals` | Preview operation and input |
| POST | `/api/actions/{key}/{verb}` | Confirm or cancel a proposal |
