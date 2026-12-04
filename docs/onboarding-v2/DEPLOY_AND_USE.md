# Onboarding v2 — deploy and use

This complete source includes optional company Markdown, invited Google sign-in, read-only spreadsheets, employment state, and the offer-letter workflow. UMANG is not implemented; keep its flag false. Existing scenarios remain behind the original routes when all flags are false.

## Deploy on your existing Render service

1. Back up your PostgreSQL database. Copy the contents of this source ZIP into your repository root (including Dockerfile, app, frontend, model, scripts, configuration and requirements files). Commit to your chosen feature branch and select that branch in Render's service settings. Do not reset your database.
2. Keep your existing APP_SECRET, DATABASE_URL, MONGODB_URI, MONGODB_DATABASE, QDRANT_URL/API key, Groq, Google Vision and Gmail settings. No database passwords, API keys or real employee documents are included in this ZIP.
3. Add these environment values to Render and redeploy:

```dotenv
FEATURE_COMPANY_CONFIG_MD=true
FEATURE_GOOGLE_LOGIN=true
FEATURE_SHEET_VIEWER=true
FEATURE_OFFER_LETTER=true
FEATURE_UMANG_RND=false
```

These are opt-in switches: the checked-in `.env.example` deliberately leaves them false. Enable Google login only after completing step 4. Company Markdown is needed to enter the address used on offers. You may first enable Markdown, sheets and offers, keeping Google login false until credentials are ready.

4. For Google sign-in (separate from Gmail mail-sending credentials), configure a Google web OAuth client with the exact authorized redirect URI `https://YOUR-HOST/api/auth/google/callback`. Set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` to that exact URI, and `APP_URL=https://YOUR-HOST`. Do not append `/` to APP_URL. These are not the Google Vision API key. Keep `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN` and `INVITE_FROM` for sending invitations/offers. Access tokens are obtained by the server, not pasted into configuration.
5. Keep `APP_ENV=production`, an HTTPS APP_URL, and TRUSTED_HOSTS containing your hostname and 127.0.0.1. Secure invitation cookies require HTTPS (local OAuth testing needs HTTPS too).
6. Render builds React automatically in the Docker frontend stage. Wait for startup complete, then check `/health/live` and `/health/ready`. The additive schema initializes automatically for PostgreSQL/SQLite; existing accounts remain active. No purge is required.

## Company setup

As super admin, open **+ → Company Markdown**. Download the template, enter the real company/owner data and address, and upload it or edit the text. Click Validate, Review changes, then Confirm. Current owner identity cannot silently be replaced through Markdown: use the existing authorized account correction flow. Versions and rollback use the same schema safeguards. Groq normalization requires the existing Groq setup; schema changes remain server-validated and confirmed.

## Invitations and sign-in

With Google login enabled, new invitations use expiring, single-use links instead of emailed temporary passwords. If Gmail is unavailable, the response exposes a copyable link once; share it privately. It is redacted from stored chat history. Resending invalidates the previous link. The invitee opens the link, then chooses Google or sets a password (subject to company login policy). Google must have the invited verified email. Unknown Google accounts are never registered automatically.

Existing password accounts continue to work. **+ → Sign-in options** links Google or creates a password for a Google-only account. Unlink requires an allowed password and signs the user out. Super admin password access cannot be disabled by company Markdown.

## Offer letters: full flow

1. Staff (super admin, owner or HR) open **+ → Offer letters**. Search by name/email, select an employee, and optionally filter Active/Inactive.
2. Create an offer version. Enter job title, department, location, manager, joining date, employment type, probation, working hours, leave, notice, expiry, currency and annual compensation components. Select the HR signatory. The current company name/address, owner name and employee name come from PostgreSQL, not the model.
3. Review and confirm generation. Download the resulting DOCX and PDF. Review the actual files and obtain company legal approval. This is a fixed built-in template; the model does not invent legal terms. Have qualified company counsel approve it for your jurisdiction before real use. The PDF uses standard fonts; check non-Latin names visually in both formats before sending.
4. Tick **Company legal review completed**, choose Gmail, then Send offer → Confirm. Only Gmail acceptance marks email delivery accepted; it is not proof the recipient received/read it. Missing/failed credentials leave the offer as a failed draft. Fix mail configuration and retry, or download/send the PDF yourself and explicitly choose **Already sent manually → Record manual delivery → Confirm**.
5. A lost Gmail response is **delivery unknown**, not a successful send. Check the sender's mailbox. Automatic retry/revision is blocked to avoid duplicate mail. After 10 minutes, authorized staff can record manual delivery after verifying it actually happened. A server interruption while sending follows the same reconciliation rule.
6. The employee's restricted onboarding screen shows required document types and their own offers. They download the offer, sign it, and upload a signed PDF/DOCX/PNG/JPEG (10 MB maximum; PDF up to 20 pages). Review and Confirm the upload. Staff may upload the signed copy on the employee's behalf.
7. A signed upload becomes **signed copy received** and does **not** activate the employee. HR/staff inspect the file, then **Verify signed copy & activate → Confirm**. This explicitly activates the pending employee. Rejecting a signed copy allows a replacement upload. Offboarded/deactivated employees require explicit reactivation first.
8. The employee clicks **Check activation status** to enter the normal chat after activation. Onboarding document submission/review and offer verification remain separate states; offer verification does not pretend government documents were verified.
9. **Revise offer** creates a new draft version and withdraws the previous version. Review/send the new version separately; there is no blind resend of stale terms. Old files/versions remain auditable. Withdraw and expiry are server-enforced transitions; expiry is checked at upload/send/verify time, even if a stored status has not yet been marked expired.

## Spreadsheets

Staff use **+ → Open spreadsheet**, or a chat employee/account list can open the matching artifact. Search/filter/sort/page the grid, resize columns, open a full window or download exactly the authorized visible data as CSV/XLSX. Artifacts expire after 24 hours; generate a fresh list to see later edits. Each API read/download rechecks current role, tenant and target accessibility. Employee accounts cannot access staff spreadsheets. Compensation and signed-offer content are not indexed into these sheets.

## Verification and limits

- Python suite is measured against 25 previously failing legacy-router tests; see VERIFICATION.md and test logs. They are not newly introduced failures and have not been weakened or removed.
- New offer tests use real temporary SQLite/auth and generated documents, with Gmail mocked. Existing v2 tests cover Google JWT/PKCE, configuration confirmation, sheets and employment ACL.
- React interaction tests exercise offer ownership controls, upload confirmation/cancel, staff verification, restricted onboarding and escaped Markdown previews. Browser visual testing, live OAuth/Gmail, live PostgreSQL and Docker execution were unavailable in this environment. Test those integrations on a staging deployment before using real employee data.
- File checks validate supported formats and reject recognized active DOCX/PDF content; they are not a malware scanner or a cryptographic signature verifier. Signed documents require human review.
- Offers and original signed uploads are stored in the existing SQL database, including BYTEA on PostgreSQL. Back up this database and control access to backups. Nothing provisions paid infrastructure or sends test mail during the test suite.
- UMANG has no live integration or UI in this delivery. FEATURE_UMANG_RND must remain false.

## Local checks

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.lock -r requirements-dev.txt
python -m pytest -q -p no:cacheprovider
cd frontend
npm ci
npm test
npm run build
cd ..
python run.py
```

For production deployment use the existing Dockerfile. Optional ONNX/GGUF dependencies remain in their separate requirement files. The existing chat provider and prompt have not been replaced.
