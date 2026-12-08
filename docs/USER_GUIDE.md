# AI.DO — User journey, functions and glossary

One guide for the application. Updated 8 December 2026.

## 1. Which version should I use?

The regular application is the default. **Agent V2 is experimental and incomplete.**
Its configuration editor, catalog, tool loop and generic confirmations are implemented,
but full company setup, document-review and offer/Google-flow parity are not proven.
Enable it in a test deployment with a copy of your database, not your live employee system.

## 2. The user journey

| Step | Person | What they do | Result |
|---|---|---|---|
| 1 | Super admin | Sign in with the administrator account configured by the operator. Register the company and confirm its name. | Company is created. |
| 2 | Super admin | Enter the owner's name and email; review and confirm the invitation. | One owner is assigned to that company. |
| 3 | Super admin | Configure employee details and accepted documents. | Company onboarding requirements are saved. |
| 4 | Owner | Invite HR with their name and email; confirm. | HR receives an invitation. |
| 5 | HR | Add an employee with name, email and phone, or preview a workbook import. Correct invalid values and confirm. | Employee account and onboarding record are created. |
| 6 | Employee | Open the invitation, sign in and complete the required password or Google sign-in step. | Access to their own onboarding record. |
| 7 | Employee | Open the checklist, upload accepted documents and review extracted details. | Documents and extracted values are recorded. |
| 8 | Employee | Submit the application after completing required document types. | Application moves to Submitted. |
| 9 | HR | Inspect the documents, review name differences and either approve or return for correction. | Onboarded, or returned to Draft. |
| 10 | Staff / employee | If offer letters are enabled: generate, review, send, sign, upload and verify the offer. | Signed-offer review is recorded; verification can activate a pending employee. |
| 11 | Authorized staff | Correct contacts, handle employee requests, export lists or offboard an employee. | Changes follow the relevant permission and confirmation checks. |

**Example chat:** HR types “add emploee Rahul, rahul@example.org, 9876543210”.
Review the proposed details, correct mistakes and confirm. A question such as
“is it saved?” should check status, not authorize another change.

These steps describe the regular application. Agent V2 does not yet replace every step.

## 3. Who can do what?

| Function | Super admin | Owner | HR | Employee |
|---|---|---|---|---|
| Register company, assign owner, rename company, edit onboarding settings | Yes | No | No | No |
| Invite the next role | Owner | HR | Employee | Nobody |
| View permitted business accounts in the same company | All roles | All roles | HR and employees | Self |
| Correct account contact details | Permitted accounts; another super admin is protected | HR and employees | Employees | Request correction |
| View ordinary employee onboarding records/documents | Not through the ordinary HR screen | Yes | Yes | Own only |
| Approve, reopen or offboard through the ordinary onboarding flow | No | No | Yes | No |
| Upload own onboarding documents and submit | No | No | No | Yes |
| Generate/send/verify offers, when enabled | Yes | Yes | Yes | Own offer download / signed upload only |
| Manage employment status, when enabled | Yes | Yes | Yes | No |
| Staff spreadsheets, when enabled | Yes | Yes | Yes | No |

Changing a person's name does not change their role. No role gets another company's
records. An employee's correction request is not an automatic approved edit.
Agent V2 can add catalog roles, but older endpoints still enforce their existing rules.

## 4. Function catalogue

| Function | What it means / how to use it | Availability |
|---|---|---|
| Sign in / sign out | Use an invited account; signing out ends the current session. | Regular app |
| Change password | Account settings; a password change revokes existing sessions. | Regular app |
| Private conversations | Each user has their own conversation history. | Regular app |
| Identity questions | Ask who you are, your company or permitted account identities; facts come from saved records. | Regular app |
| Search/select a person | Use name, email or ID. Choose explicitly when several people match. | Regular app |
| Invite / resend | Send access to the next permitted role. Check delivery before resending. | Regular app |
| Add employee | HR enters required contact details, reviews and confirms. | Regular app |
| Import workbook | HR previews XLS/XLSX rows; invalid or duplicate rows need correction. | Regular app |
| Correct account details | An authorized person reviews the exact target and changed values. An email change can end the target's sessions. | Regular app |
| Employee requests | Employee asks for a correction or help; staff review the request. Requests can be tracked and cancelled where allowed. | Regular app |
| My checklist | Shows the company-required document categories and what remains missing. | Regular app |
| Document upload / preview | Employee uploads their own accepted file; authorized staff can inspect stored document previews. | Regular app |
| OCR and field correction | Extracts text from PAN, Aadhaar, cheque or passbook. Review the result; OCR is not identity authentication. | Configured OCR required |
| Name review | Staff inspect matching, missing or conflicting names and record a decision. | Regular app |
| Submit / approve / reopen | Employee submits; HR approves or returns the application for corrections. | Regular app |
| Offboard | HR ends active onboarding access and retains the record/history. | Regular app |
| History / audit | Records document revisions, edits and review decisions. | Regular app |
| Onboarding settings | Super admin edits the company configuration through the settings UI. | FEATURE_COMPANY_CONFIG_MD |
| Past settings | View/download old settings and confirm reuse of an earlier version. | FEATURE_COMPANY_CONFIG_MD |
| Google sign-in | Invited users can use a configured Google identity; unknown accounts are not publicly registered. | FEATURE_GOOGLE_LOGIN |
| Link / unlink Google | Sign-in options manage an account's linked identity, subject to password and login policy checks. | FEATURE_GOOGLE_LOGIN |
| Spreadsheet / CSV / XLSX | Staff open, inspect and export authorized employee/account data. | FEATURE_SHEET_VIEWER |
| Offer workspace | Select an employee and enter designation, department, location, manager, joining date, employment terms and compensation components. | FEATURE_OFFER_LETTER |
| Generate offer | Review and confirm a version; download DOCX/PDF for company review. | FEATURE_OFFER_LETTER |
| Send offer | Confirm company legal review and send through Gmail, or explicitly record an actual manual delivery. | FEATURE_OFFER_LETTER |
| Signed copy | Employee or staff uploads a signed copy; this alone does not activate the employee. | FEATURE_OFFER_LETTER |
| Verify / reject signed offer | Staff inspect the file and confirm the decision. Verification can activate a pending employee. | FEATURE_OFFER_LETTER |
| Revise / withdraw / expire offer | New terms require a new version; old versions remain recorded. | FEATURE_OFFER_LETTER |
| Employment active / inactive | Separate employment access state, managed by authorized staff. | Offers or Google feature enabled |
| Config Studio | Guided field/document/step/list editor with raw Markdown, impact preview, publish and seven-day undo. | Experimental FEATURE_AGENT_V2 |
| Catalog employee form / lists | Published V2 fields drive the experimental create form and paged/exported lists. | Experimental FEATURE_AGENT_V2 |
| Agent tools / action bundles | Model proposes catalog actions; server validates, previews and confirms them. Some multi-step failures can be compensated. | Experimental FEATURE_AGENT_V2 |
| Leave, payroll, statutory calculations, UMANG | Not completed in this delivery. Offer compensation is not a payroll system. | Unavailable / unfinished |

Default onboarding collects name, email and phone and requests PAN + Aadhaar and one
accepted bank proof. Actual company settings govern the checklist. Uploading the
same document type twice does not make two different government document types.
Unsupported extractors should not be treated as working just because a category is named.

Offer states include Draft, Sent, Signed copy received, HR verified, Rejected,
Withdrawn and Expired. **Gmail accepted** means the mail service accepted a request,
not that the employee received/read it. **Delivery unknown** needs mailbox inspection
before another send. Onboarding status, employment status and offer status are separate.

## 5. Enable Agent V2

### Render or another hosted deployment

1. Deploy the supplied source and keep the existing database, MongoDB and other
   connection settings. Take a backup; enabling V2 does not require a data purge.
2. Open your service's **Environment** settings and set:

```dotenv
FEATURE_AGENT_V2=true
GROQ_MODEL=qwen/qwen3.8-27b
GROQ_BASE_URL=https://api.groq.com/openai/v1
```

3. Set **GROQ_API_KEY** privately to a valid key. Do not put it in Git or chat.
   The model name above is this code's default; availability on your Groq account
   has not been verified. If Groq rejects it, use a supported tool-calling model ID.
4. Save and redeploy. Feature routes and additive database tables initialize at startup.
5. Sign in as a super admin assigned to a company. Open **+ → Config Studio**.
   HR can open **Employee records** for the experimental catalog form and lists.
6. Test adding a field, publishing with confirmation, opening a list and a harmless
   chat read. Missing model credentials do not prevent guided Studio editing, but
   model-driven chat will show an unavailable message.

### Local development

Set the same variables in your private environment, build the frontend, then restart:

```bash
python -m pip install -r requirements.lock
cd frontend
npm ci
npm run build
cd ..
python run.py
```

For a temporary Bash session, `export FEATURE_AGENT_V2=true` enables the flag for the
process you start from that session. The app also loads a local environment file.
Keep the existing required database, app URL, app secret and login values configured.

### Switch back

Set `FEATURE_AGENT_V2=false` and restart/redeploy. This restores the regular chat
entry point; it does not undo records/configuration already changed during testing.
V2-only custom roles may lose access with the flag off. Prefer a copied test database.

### V2 limits to understand

- There is no production cutover certification. Full company creation/initial-owner,
  document review, offer lifecycle and Google lifecycle are not fully migrated.
- Old structured chat buttons can be rejected on V2. Use its current proposal card.
- V2 Studio does not yet update every older form, OCR checklist and letter screen.
- Studio's Offer letter section is not a complete editable template/signer builder.
- Complete leave, bulk import, arbitrary attachments, delegation and SLA escalation
  are not implemented in the new engine.
- A V2 confirmation uses a token tied to your account, company, role and record
  versions. If something changed, request a fresh preview.

### Other switches are separate

| Variable | Enables |
|---|---|
| FEATURE_COMPANY_CONFIG_MD=true | Existing onboarding settings and past versions |
| FEATURE_GOOGLE_LOGIN=true | Google invitation/sign-in routes; requires Google OAuth configuration |
| FEATURE_SHEET_VIEWER=true | Existing staff spreadsheet viewer |
| FEATURE_OFFER_LETTER=true | Existing offer-letter workspace |
| FEATURE_UMANG_RND=false | Keep false; integration is unfinished |

Turning on Agent V2 does **not** automatically turn on these other features.

## 6. Glossary

| Term | Plain meaning |
|---|---|
| Super admin | Administrator responsible for company setup and protected settings. |
| Owner | Company's business account holder who appoints HR. |
| HR / HR admin | Staff member who manages employee onboarding. |
| Employee | Invited person who completes their own application. |
| Tenant | One company's isolated set of accounts and records. |
| Invitation | Access offered to a specific email/account. |
| Draft | Work is incomplete or returned for corrections. |
| Submitted | Employee has sent the application for HR review. |
| Onboarded | HR has approved the onboarding application. |
| Active / inactive | Employment-access state; separate from document submission. |
| Proposal / preview | Exact changes shown before saving. It is not a completed change. |
| Confirm | Authorize the displayed change. The server checks permissions again. |
| Cancel | Stop the pending proposal; it does not undo an earlier saved change. |
| Revision / version | Saved record number used to detect another tab's edits. |
| OCR | Reading text from a document image. Extraction can be wrong. |
| Name match | Comparison of recorded and extracted names; not government verification. |
| Audit | History of who performed an action and what happened. |
| Archive / soft delete | Hide from active use while retaining stored information. |
| Undo / reuse past settings | Apply an earlier configuration through a new reviewed change. |
| Catalog | Published definitions of fields, lists, actions and workflows used by V2. |
| company.md / rules.md | V2 authoring documents for company requirements and permissions. |
| Module / feature flag | A capability that the operator explicitly switches on. |
| Tool | A structured function the model requests; the server controls execution. |
| Action bundle / saga | Ordered changes with separate commits; failure can leave completed steps that need review. |
| Compensation | A safe corrective action for a completed step; not guaranteed global rollback. |
| Job / outbox | Saved background work awaiting processing, such as an invitation. |
| PII | Personal information such as contact, identity and bank details. |
| CSRF | Browser protection against unauthorized write requests. |
| API | Server functions used by the interface or an authenticated integration. |

## 7. When something goes wrong

| What you see | What to do |
|---|---|
| Sign-in required / 401 | Sign in again. Password changes can end existing sessions. |
| Permission denied / 403 | Check the role; rewording a request does not grant access. |
| Record changed / 409 | Refresh and review a new proposal. |
| Invalid fields / 422 | Correct the highlighted values. |
| File too large / 413 | Reduce size or split the supported document. |
| Rate limited / 429 | Wait before retrying. Do not repeatedly confirm the same task. |
| Assistant unavailable | Check provider/model settings. Review any saved result or pending card before retrying. |
| Invitation/offer delivery unknown | Inspect the sender mailbox before resending. |
| Config Studio missing | Verify the V2 flag, restart, frontend build and company-assigned super-admin login. |

Personal data stays company-scoped, and private chats are not public employee lists.
Authorized context may be sent to the configured cloud model. Original onboarding
uploads and offer files can be retained in SQL; protect the database and its backups.
Never paste API keys or passwords into chat. No purge or remote deployment was
performed by this documentation update.

## 8. Verification snapshot

Application checkpoint: 349 passed, 25 existing failures, 2 skipped in the full-suite
run; the later focused V2 suite passed 28 tests with 2 skips. Frontend: 23 passing
checks and a successful build. Real-browser acceptance, live provider quality and a
real PostgreSQL deployment were not certified. This guide consolidates user-facing
instructions; old patch notes and historic test reports are not another user manual.
