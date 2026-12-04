# Current company-setup inventory

Source inspected before the optional Markdown flow: customer_setup.py, organizations.py, tenant_metadata.py, EmployeeInput, and the live invitation handlers.

| Item | Current collection/storage | Constraint |
|---|---|---|
| Company name | tenants.name; registration and rename | One assigned company per super admin |
| Owner name/email | users via InviteContact | One owner; server-assigned owner role |
| Owner phone | Not collected by InviteContact | Optional Markdown contact metadata is additive, not an existing auth/profile column |
| Address | Not collected by setup chat | Additive display metadata for the requested offer letter, not a statutory identifier |
| Employee fields | tenants.config.fields; serialized custom values in employees.metadata | 3–100 fields; unique name/email/phone; text/number/date/boolean; reserved system keys rejected |
| Fields applies-to | Not configurable | Always employee in this release |
| Government rules | government_minimum, government_types | Default two distinct PAN/Aadhaar; minimum 0–2 bounded by available types |
| Bank rules | bank_minimum, bank_types | Default one passbook/cheque; minimum 0–2 bounded by available types |
| Stages | config.stages | Exactly draft/submitted/onboarded |
| Tracks | EmployeeInput.track | Exactly client/onboard/validate; not a custom workflow engine |
| Client | EmployeeInput.client | Free-text employee value; default empty, not company-level labels |
| Optional HR in legacy combined provision | users; provision accepts hr | Normal live hierarchy is owner appoints HR; new MD does not grant or create arbitrary roles |
| Versions and migrations | tenant_schema_versions | Stale version rejection; reviewed custom renames/type conversions; no destructive field removal |

No GSTIN, PAN, TAN, CIN, Udyam, NIC, MSME, turnover or ISO fields are introduced. The template reproduces DEFAULT_CONFIG exactly for employee fields and document rules. Address and optional owner phone are the explicit additive display metadata required by this request. Login policy and offer settings are accepted only with their respective feature flags enabled.
