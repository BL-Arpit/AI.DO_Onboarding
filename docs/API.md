# Business API

Authenticated session cookie is required. Writes also require the server-issued `X-CSRF-Token`. Body values cannot select another acting role or company. Mutating REST endpoints perform their operation directly; chat creates a proposal then invokes the same handler only after explicit confirmation.

| Method/path | Purpose | Access |
|---|---|---|
| GET `/api/identity?subject=self` | Current logged-in identity from SQL | All roles |
| GET `/api/identity?subject=owner` | Current owner from SQL | Owner / super admin |
| GET `/api/identity?subject=hr_admin` | Current HR identities | HR / owner / super admin |
| GET `/api/identity?subject=account&target=<exact email>` | Exact role-visible account | Per read policy |
| POST `/api/organizations/register` | `{ "name": "BridgeLabz" }`; company registration before owner assignment | Unassigned super admin |
| GET `/api/organizations/setup-state` | `company_registered`, `owner_assigned` | Authenticated company |
| POST `/api/organizations/current/owner` | `{ "owner": { "name": "Arpit Sahu", "email": "arpit@example.org" } }` | Assigned super admin, no existing owner |
| PUT `/api/organizations/current/name` | `name`, `expected_version`, optional owner correction fields | Super admin |
| GET `/api/organizations/current` | Current onboarding field/document schema | Authenticated company |
| PUT `/api/organizations/{id}/schema` | Versioned schema mutation | Same-company super admin |
| GET `/api/administration/accounts?q=<name/email>` | Accounts caller can EDIT; not caller identity | SA / owner / HR |
| PUT `/api/administration/accounts/{id}` | `{ "revision": "...", "fields": { "name": "Rishikesh Kharade" } }` | Per edit matrix |
| POST `/api/conversations/{id}/turn` | Natural-language planning or authenticated UI action | Own conversation only |

Unchanged onboarding upload/submission/review/request APIs remain. `/api/organizations` POST remains a legacy compound provision endpoint for backward-compatible clients; new chat uses separate register/owner steps.

Validation: 401 sign-in required; 403 disallowed role/operation; 404 unknown or unavailable record; 409 stale revision or single-owner/company conflict; 422 invalid/unknown fields; 429 model rate limit. Model availability is never an excuse to fabricate an identity or report a write succeeded.
