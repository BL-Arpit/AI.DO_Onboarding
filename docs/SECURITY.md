# Optional onboarding-v2 security

All five feature flags default OFF. The original role policy and invitation hierarchy remain authoritative. New actions use FEATURE_ACTIONS and authorize_feature in app/security/policy.py; target tenant and employee ownership are rechecked server-side. A model, Markdown file, sheet cell, invitation URL or Google claim cannot grant a role.

| Feature action | Super admin | Owner | HR | Employee |
|---|---|---|---|---|
| Read/write company Markdown | Yes | No | No | No |
| Manage employee employment state | Yes | Yes | Yes | No |
| Create/read/download employee sheet | No | Yes | Yes | No |
| Generate/send/verify offer | Yes | Yes | Yes | No |
| Read/upload signed offer | Yes | Yes | Yes | Own only |
| Link/unlink own Google identity | Self | Self | Self | Self |

Invitation creation is narrower than account editing: super admin → owner, owner → HR, HR → employee. Cross-tenant requests never obtain a record. Employees cannot see another employee's offer even within their tenant.

Employment rules activate only with FEATURE_GOOGLE_LOGIN or FEATURE_OFFER_LETTER. Existing accounts backfill active; new employees are inactive/pending_verification. They may authenticate to upload their own onboarding documents, but other business endpoints return 403. The frontend must use the restricted workspace, not the normal chat. Staff roles are not made pending. Explicit deactivation revokes all sessions. The state service distinguishes employment state from the existing draft/submitted/onboarded document workflow.

Every new state mutation uses the existing audit writer. New business changes require an actor-bound, tenant-bound, expiring single-use server proposal and a separate confirmation request. Cancellation and expired proposals cannot authorize writes. Audit details contain action codes, not file content or secrets.

The legacy env-triggered reset remains in place. Its explicit table list is extended for new feature-owned records only. No login throttle, session lifetime or password migration behavior is removed.


## Prior-release security notes (historical)

The following notes are retained from the original release. Earlier single-tenant/week-1 descriptions are historical; the current code and matrices above describe tenant isolation and optional features.

# Security design and scope

## Implemented controls

- Argon2id password hashing (64 MiB memory, three iterations, parallelism two); no plaintext password in the database. Legacy scrypt hashes are verified only to migrate an existing account, then rehashed on successful sign-in.
- Random 256-bit session tokens; only SHA-256 token hashes are stored. Cookies are HttpOnly, SameSite=Strict, path=/ and Secure when configured for HTTPS/production.
- Eight-hour default absolute expiry and 30-minute default idle expiry. Logout revokes the current session; password change/recovery revokes all account sessions.
- HMAC CSRF token tied to the session and APP_SECRET. Every authenticated mutation requires its header; browser-supplied origins are checked separately. Login accepts structured JSON, and cross-origin unsafe requests are rejected.
- Explicit trusted hosts, production HTTPS public origin, no wildcard CORS, content-security policy, no frame embedding, nosniff, no-referrer and no-store headers. Production responses include HSTS for the TLS-facing deployment.
- Login attempts are rate-limited by persistent HMAC-hashed IP/account subjects. No process-local dictionary is the only throttle. Subjects older than one minute are cleaned as login requests arrive.
- Parameterized SQL; allowlisted schemas and actions; no model-generated SQL or Python; no model-generated confirmation operation.
- One employee target at a time, single-use scoped confirmations, expiration and stale-version rejection. Mutation audit writes share their database transaction.
- Bounded upload/body/image/PDF limits and OCR slots. Original files use temporary storage and are removed after processing. The source filename is not used as a filesystem destination.
- Model provider keys stay in the server environment. Configured URLs require HTTPS and redirects are not followed. The application does not silently switch providers or extraction modes.
- JSON errors avoid echoing passwords, tokens, provider responses and submitted field values. Request logs include request ID, method, path, status and duration, not headers, bodies, filenames or query text.

## Boundaries

This week 1 build is a single-tenant operator system, not a multi-tenant authorization layer. There is no public signup, MFA, SSO, external password recovery, authoritative government/background/DL verification, antivirus scanner, immutable audit store or automated privacy-law compliance certification. Use an organization-approved identity gateway if those controls are required before exposure.

SQLite and extracted employee values/chat are not application-encrypted at rest. Protect the host volume, backups, environment, operating-system account and access to the source fixture. Use full-volume encryption and your organization's retention controls. Soft-deletion retains data; it does not implement a statutory erasure process.

Cloud provider use sends typed chat and selected basic employee context to the chosen endpoint. Uploaded images and extracted fields are not added to provider context by the application, but a user can type those values in chat. Review the account's retention and data-sharing settings before enabling real accounts. `store=false` is not a universal cross-provider no-retention guarantee.

The exact-PAN fixture is a manually annotated mock. Its values and provenance marker remain distinct from genuine OCR; an audit always identifies mock data as needing review. A parsed PAN format, name match or extraction success is not identity authentication.

## Operations

Serve only behind TLS. Keep the internal application port on loopback or a private container network. Do not trust arbitrary X-Forwarded-For headers: the reference launcher ignores forwarded headers. A TLS reverse proxy therefore appears as one client address to the app's IP throttle, which is conservative for the single-operator profile.

Protect `.env`; rotate APP_SECRET by restarting (existing CSRF tokens become invalid). Revoke existing sessions when rotating credentials. Run dependency/security scanning, platform-specific acceptance, restore testing and an independent security review before deployment. Never label passing functional tests as a penetration test.

Primary middleware reference: https://www.starlette.io/middleware/

### Google and invitation protections

- No Google password collection. ID tokens are cryptographically checked by pinned google-auth/PyJWT against Google's fixed JWKS endpoint, including issuer, audience, expiry, issued-at, nonce, verified email and authorized party.
- First invited sign-in requires the verified email to match the hash-bound invitation. Unknown accounts cannot self-register. Returning linked identities resolve by sub before any email lookup; sub mismatches fail closed. Super-admin Google email must match SUPER_ADMIN_EMAIL, and that database account must already exist.
- Secure state cookie + server HMAC, nonce, PKCE, one-time state consumption and single-use invitation transactions defend against login CSRF, code/token replay and account takeover. User-supplied callback/provider URLs are never followed.
- Invitation creation is part of account creation's SQL transaction; raw link material lives only in request context until delivery. Token hashes are persisted. Copyable fallback links are removed from persisted conversation data and returned only once.
- Password invitation acceptance creates the same opaque, hashed session/CSRF as before, with no temporary password reset step. Google-only users can add a password through authenticated CSRF-protected account settings before unlinking. Unlink revokes sessions.
- No provider token, OAuth code, invite link or unverified claim is logged. The middleware logs paths, not query strings. Email-link query strings may still be visible to email clients or upstream infrastructure; TLS, no-referrer, short lifetime and single-use limit that unavoidable bearer-link risk.

### Spreadsheet artifacts

Super admins can create account sheets only; owners and HR can create employee/account sheets through their existing directory permissions. Employees cannot open staff sheets. The role matrix's sheet row is therefore source-dependent (super-admin yes for accounts, no for employee roster). Every artifact binds a tenant and role scope and expires after 24 hours. Current soft-delete/account authorization is rechecked for every row on read and download, so an artifact cannot preserve access after a role or tenant change. Only declared visible columns leave the API; snapshot target IDs are internal. No document images, bank-document extraction fields or offer compensation are added to roster sheets.

Artifact creation is an audited read-side projection, not a business mutation; asking to list data creates it without a second business confirmation. Downloads contain exactly the visible filtered/sorted data. CSV cells and headers with formula prefixes are escaped; XLSX cells are explicitly text-typed. No macros or hidden columns are generated. The legacy master export is unchanged.

## Agent V2 security boundary (experimental, default off)

The server authenticates the SQL actor, compiles tenant/row predicates, masks
columns, validates arguments and confirms mutations. Neither conversation history,
Markdown nor model tool calls can create SQL, choose an actor or cross a tenant.
Default compiled account permissions have an old/new role × target × read/write
equivalence test. Custom-role login is enabled only on V2; legacy endpoint role
checks remain unchanged, and a compiled grant does not bypass those checks.

| Threat | Enforcement | Remaining limit |
|---|---|---|
| Prompt injection / invented authority | Strict tools, catalog allowlist, server authorization, immutable guardrails | Model answers can still be wrong; live evaluation is required |
| Cross-tenant or employee snooping | Server tenant predicate, self/team scopes, per-row masks | PostgreSQL integration needs a real database run |
| Reused, stolen or stale confirm token | Hash, actor, tenant, role, policy version, expiry, row versions, one-use state | A running process crash needs manual review |
| Hidden field leakage | Active catalog, masked queries/exports, history boundary on policy changes | Legacy screens and historical chat are not fully migrated |
| PII reads | Audit contact/private-field reads and own trace access | Audit retention/encryption policy is operational work |
| Secret disclosure | Environment-only provider/mail credentials; hashed confirmation/invitation tokens | Provider receives authorized prompt data; operators control its configuration |
| Formula injection | Existing safe CSV/XLSX export helper | Export row cap is 50,000 |
| Duplicate job delivery | Stable job keys, leases, activation check, bounded retries | External email is at-least-once |
| Permission change while a plan is pending | Fresh SQL role/disabled/must-change checks, policy version and row preconditions | Retained service handlers still apply legacy policy too |

A trace is readable only by its original actor in its original tenant, and only
while the current role and catalog version match its saved version. The read is
audited. Traces are sensitive operational data, not public debugging artifacts.
Platform checks protect other super-admin accounts even if an authored rule is
broadened. Markdown cannot edit passwords, role columns, session tokens or disabled
flags through employee custom fields.
