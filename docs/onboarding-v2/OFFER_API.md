# Offer-letter API

All endpoints exist only with FEATURE_OFFER_LETTER=true. Read access uses the existing authenticated session. Writes also require X-CSRF-Token and a non-temporary account. Employee access is restricted to the employee's own tenant/profile/offer. No request accepts a trusted role from the model or browser.

| Method/path (prefix /api/offers) | Purpose | Roles |
|---|---|---|
| GET /employees?q= | Employee selector, max 100; search for more | Super admin, owner, HR |
| GET /defaults | Configured validity_days (default 14) for the terms form | Staff |
| GET /signatories | Active HR names/IDs in current tenant | Super admin, owner, HR |
| GET /mine | Own versioned offers | Employee |
| GET /employee/{id} | Version history, terms and authorized file metadata | Staff, or self |
| POST /employee/{id}/generate/preview | Validate terms and employee_version; propose generation | Staff |
| POST /{id}/resend/preview | Propose replacement version with current record data | Staff |
| POST /{id}/transition/preview | Propose sent/hr_verified/rejected/withdrawn/expired, requiring current revision | Staff |
| POST /{id}/signed/preview | Multipart file + revision; validate and stage signed copy | Staff, or self |
| POST /confirm | Apply server-owned confirmation_id and operation atomically | Original authorized actor |
| GET /files/{id} | Authorized original/generated attachment; SHA256 header | Staff, or self |

Preview returns `{confirmation_id, operation, expires_in}` (10 minutes). Confirm body contains only the returned confirmation_id and operation: offer.generate, offer.change or offer.upload. Confirmation payloads live on the server. Used/expired/stale tokens cannot write. DELETE `/api/feature-actions/{confirmation_id}` cancels the original actor's proposal. Signed staging expires after 15 minutes; obsolete staged content is removed on subsequent uploads.

Generation body has employee_version plus terms: designation, department, work_location, reporting_manager, joining_date (YYYY-MM-DD), employment_type (full_time/part_time/fixed_term/internship/contractor), probation, currency (three uppercase letters), compensation (1–20 `{label, annual_amount}` entries, nonnegative decimal), working_hours, leave_policy, notice_period, valid_until, optional hr_signatory_id. Employee must be enabled/not offboarded and company address/owner/HR signatory must exist. Missing fields return 422; stale state returns 409.

Sending requires `legal_review_confirmed=true`. `manual=true` means the authorized operator explicitly attests the file was sent outside this API; it is not a fallback that silently claims success. Automatic Gmail delivery commits an in-flight marker before the network call and records its outcome afterward. Unknown outcomes cannot be automatically retried. A later manual reconciliation requires at least ten minutes and a new confirmation.

Human verification requires signed_copy_received and a stored signed file. The same SQL transaction activates a pending employee and audits the event. Uploading alone never activates. No cryptographic signature or government-identity verification is claimed.

Tables: offer_letters (versioned terms/status/revision), offer_files (generated/signed content + SHA/MIME/size/uploader), offer_upload_staging (short-lived pre-confirmation content). Both SQLite and PostgreSQL schemas are additive; PostgreSQL uses BYTEA for content. Sensitive compensation stays in SQL and is excluded from spreadsheet/vector indexing.
