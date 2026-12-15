# Validation — light interface and configured owner capacity

Source UI: RBAC-vision, commit 7bcc883878559c8c042ba5e3ad8bbd4bffa973b2. Its continuous-chat layout and request/result adapters remain; the palette and header were updated as requested.

| Check | Result |
| --- | --- |
| JavaScript suite, including real Python tool bridge | 44 passed; 2 PostgreSQL-only tests skipped because no local PostgreSQL server is installed in this session |
| Frontend suite | 28 passed, including active entry/header, action menu, confirmation and sign-out |
| Python pipeline/provider suite | 12 passed (4 unittest pipeline tests plus 8 provider tests run directly) |
| React production build | Passed |

New engine tests create six owners in one company, enforce a configured cap, reject stale invitations after configuration changes, inherit unlimited defaults for existing configurations, reject invalid limits, keep configuration private to authorized roles, verify HR approval of another person, forbid self-approval, test optional maker separation, and restrict checker capabilities.

History, existing compiled/legacy permission layouts, native data preservation, authentication, CSRF, invitation claims and reviewed commits remain covered by the JavaScript suite. Mongo history uses a deterministic fixture. The bridge uses a local model fixture through the real Python pipeline; no live Groq request is made.

No rendered browser acceptance or screenshots are claimed: this environment has no usable Chromium binary. Docker images were not built. Live Render, PostgreSQL, MongoDB, Groq and mail accounts were not accessed or changed. Private environment files are excluded from the package.

Additional regressions verify account rosters when employees/workflows are empty, configured approver membership, role filtering, disabled accounts and cross-company isolation; omission of empty UI tables; plain SVG-free assistant prose; and pipeline suppression of empty/duplicate cards. The real provider was not called, so natural-language tool selection was not live-tested against Groq.

Provider regressions cover server-configured choice validation, absence of credentials/endpoints in browser choices, explicit remote private HTTP opt-in, rejection of public/metadata plain-HTTP targets, separation of Groq and Ollama credentials, Ollama-compatible request parameters and the active frontend selector. Ollama was simulated, not contacted on a real PC. Local inference quality and speed have not been benchmarked.

Timeout regressions verify independent local turn/request budgets, bounds validation, unchanged Groq budget, and connection versus inference timeout classification. The platform timeout and capability/conversation leases derive from the same configured turn budget. No long real wait or inference on the user's PC was performed.
