# AIDO application guide

## Request flow

The React client uses frontend/src/api.js. FastAPI validates request bodies before entering the relevant service. Production documentation routes remain disabled. A local Swagger wrapper can use app.openapi() to expose the grouped routes and request models. Login returns a session cookie and CSRF token. Use the same browser origin for API and UI.

ConversationService claims the private thread, then routes explicit identity and panel reads without inference. ConversationRepository persists a user and assistant pair in one insert. If inference is needed the service closes the transaction before the network request. Each tool dispatch checks the authenticated principal and thread lease again. The final transaction conditionally releases the lease and writes both messages. Failure rolls back and attempts a separate token-scoped release.

HistoryCache is a per-process, tenant/user/thread-scoped LRU. It keeps at most 16 pages for 120 seconds with a 32 KiB serialized payload limit per page, excluding object overhead. Each read checks the newest cached message against the database and reads subsequent inserts. A missing anchor or expired entry triggers a fresh read. This assumes append-only history. Restart workers after any manual history edits or reset. Logout evicts this user's pages. Structured record cards, approvals and active invitations bypass the cache. Authorization, uploaded bytes, employee rows and approval decisions always come from live sources.

The graph is compiled once per process. The model client, timeouts, validators, dispatch callbacks and tool result cache belong to a single turn. Plan.apply validates access, version and input before dispatching a registered command. The special plan.execute sequence resolves references only to earlier outputs. Confirmation rechecks state before committing. Do not add an operation without registering its commands and updating the permission tests.

## Editing prompts

Edit config/PROMPTS.md for internal model instructions. Keep section keys unchanged. config/first-run.md is the user-visible setup form. Its labels are parser inputs. Tool schemas belong in config/tools.json. Restart workers after editing runtime settings or prompts. Never send the internal prompt catalog to the frontend.

## HTTP API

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
| POST | `/api/conversations` | Create a new private conversation |
| GET | `/api/conversation-home` | Find or create a private conversation |
| GET | `/api/conversations/{key}` | Read messages with optional cursor |
| POST | `/api/conversations/{key}/turn` | Send text and optional provider |
| GET | `/api/config/history` | Configuration snapshot IDs |
| GET | `/api/proposals/pending` | Pending reviews for current actor |
| GET | `/health` | Process readiness |
| GET | `/api/schema` | Permitted operations and model profiles |
| POST | `/api/uploads` | Stage filename and base64, optionally thread_id |
| GET | `/api/files/{key}` | Download an authorized generated offer |
| POST | `/api/proposals` | Preview operation and input |
| POST | `/api/actions/{key}/{verb}` | Confirm or cancel a proposal |
| GET | `/api/setup` | Read configured company and revision |
| POST | `/api/setup/draft` | Request a model-assisted schema suggestion |
| POST | `/api/setup/preview` | Check settings and invitations without writes |
| POST | `/api/setup` | Revalidate and commit an approved draft |
| GET | `/api/hr/documents` | List authorized documents |
| GET | `/api/hr/documents/{key}` | Render a permitted page |
| GET | `/api/sheets/{key}` | Read authorized workbook or employee rows |

## Company setup

Use the first screen after sign-in or reopen Company setup as an owner or super admin. On initial setup an owner can start if there is no resident super admin. Use a super admin to add owners and an owner for subsequent HR invitations.

### Five editable steps

1. Enter company details and define departments, locations, job titles and reporting order.
2. List the owners and HR accounts. Enter a name and email separated by a vertical bar. A single HR admin can review and approve. Leave the verifier blank or repeat the same name and email to invite only once. Enabling owner-managed HR grants all owners HR operations for employee records, onboarding and documents, subject to existing policy. Stakeholder notes confer no access.
3. Define extra employee fields and optional tables. Departments come from step 1.
4. Set document types, minimum counts and letter templates.
5. Choose deadlines and independent approval. Independent approval needs two distinct HR-capable accounts. Employees cannot approve their own onboarding.

Select any step directly. The browser keeps a draft in session storage scoped to the account, workspace and settings revision. Refreshing the same tab restores it. Closing the tab can discard it. Sign out from the wizard to clear the draft. Existing accounts remain active if omitted. Use account management for removals.

Review shows all five sections. Optional instructions can propose new tables or employee fields. Only this action uses the configured model. Standard preview validates the draft and lists new invitations without provisioning. Editing invalidates the preview. Approve and save validates again, commits the configuration and queues invitations. Delivery occurs after commit and requires a configured mail sender.

### Tables and rules

Employee fields use text values. Name, email and phone are standard. Put other fields under required or optional columns. Required fields are checked on normal employee creation. The approved nine-person Google migration remains a separate path. Existing employee data is retained. The employee drawer uses configured columns. New deadlines apply to future onboarding workflows. The different-person rule uses the existing onboarding transition.

To add a service table, replace Table: None with a line like this.

    Table: equipment | employee_id text, asset_tag text, issued date, returned yes_no

Specify up to 20 tables and 100 columns per service table. Every generated table has a record_id primary key. Use lowercase names up to 29 characters. No SQL, formulas, foreign keys or executable instructions are accepted as schema definitions. Tables are named aido_co_<tenant hash>_<name>. The employee table stores configured fields alongside the platform record. Legacy installations keep the standard employee columns in their original table. Extra tables are empty structures for future integrations. Listing a future service does not create an API or grant access.

Edits can add tables and columns. Leave existing names and types intact. Reopen the editor if another administrator changed the configuration. Do not rename or delete live columns through Markdown.

### Letters

Choose No and Generic independently for the offer and approval formats. For custom wording, choose Yes and supply one line using literal \n for line breaks. Offer placeholders include {{company.name}}, {{company.signatory}} and {{record.employee_name}}. Approval wording is stored for future use. No approval letter is generated. Review generic wording before business use.


## Review submitted documents

Sign in as an HR admin, HR verifier or an owner with owner-managed HR. Select the shield beside Employees or choose Review documents from the plus menu. Search by employee name or document type. Select a row to open a read-only page and use the arrows to move through a PDF. Expand for a larger view.

Only active, usable PDF, JPEG and PNG evidence linked to a submitted or onboarded employee is eligible. A private upload by itself stays hidden. Existing employee read permissions still apply. Previewing does not approve a document.

GET /api/hr/documents lists authorized entries. GET /api/hr/documents/{evidence_id}?page=1 returns a rendered JPEG with X-Page-Count. Each request checks the session, role, tenant, record ownership, file digest and submission status. The original upload remains unavailable through the download endpoint. Displayed pixels can still be captured.

Deploy the updated requirements and rebuild the Docker image. The standard image already includes Poppler. No database changes or model calls are required.

## Excel workspace

Upload Excel with + → Upload document → Upload. The first worksheet opens in the same read-only panel as the employee directory. Search, expand or open the preview in a new tab. Opening another sheet replaces the current preview. No edits or copies are saved. Use unique headers. Limits are 2,000 data rows, 100 columns and 10 MB. Import up to 100 employees at once.

Review with AI checks all rows locally for missing required fields and duplicate emails. Only the counts, row numbers, missing field names and up to twelve issue examples are used as review context. No tools are available to that review. Ordinary chat can request authorized cell data through read_file in bounded batches. Ask for an import explicitly and check the proposed changes before confirming.

GET /api/sheets/{key} returns extracted data to the uploader. Raw uploads are excluded from the download route. Authorized users can still copy visible values. Generated offer artifacts retain separate access.


## Workflow catalog

| Flow | Trace sequence |
|---|---|
| Password login and renewal | auth.login, auth.session, auth.password, auth.logout |
| Google | oauth.start then oauth.callback in separate requests |
| Model-assisted chat | chat.turn, workflow, graph.infer, model.call, graph.execute, tool.dispatch |
| Upload | upload.receive, document.stage, document.extract, optional ocr.command |
| Read | record.query or document.read |
| Proposal | review.preview, operation, operation.step, graph.review |
| Decision | review.transaction, review.decision, then operation on confirmation only |
| Invitation and delivery | account.change, mail.batch, mail.send |
| Offer file | offer.generate, document.stage |

### Per-operation trace lookup

Search the operation field using the ID below. Inspect child operation.step spans for each command. Roles are baseline candidates. Tenant policy, ownership, record versions and validation can narrow access. configuration.publish_document is disabled. For plan.execute, nested operations run in order under one review.

| Operation | Purpose | Roles | Commands in order |
|---|---|---|---|
| `company.setup` | Set up company | super_admin | tenant.create → account.invite → account.assign_tenant |
| `invite.owner` | Invite owner | super_admin | account.invite |
| `invite.hr_admin` | Invite hr admin | owner | account.invite |
| `invite.operation` | Invite operation | owner | account.invite |
| `invite.hr_approver` | Invite approver | owner | account.invite |
| `invite.recruiter` | Invite recruiter | owner | account.invite |
| `invite.employee` | Invite employee | hr_admin | account.invite |
| `account.update` | Update account | super_admin, owner, hr_admin | account.update |
| `account.reset` | Reset account | super_admin, owner, hr_admin | account.reset |
| `account.disable` | Disable account | super_admin, owner, hr_admin | account.disable |
| `account.resend` | Resend account | super_admin, owner, hr_admin | account.resend |
| `employee.create` | Add employee | hr_admin | account.invite → record.create |
| `employee.update` | Update employee | hr_admin, employee | record.patch → account.update |
| `onboarding.submit` | Submit onboarding | employee, hr_admin | record.transition |
| `onboarding.onboard` | Approve onboarding | hr_admin, operation, hr_approver | record.transition |
| `onboarding.reopen` | Return for correction | hr_admin, operation, hr_approver | record.transition |
| `onboarding.offboard` | Offboard employee | super_admin, owner, hr_admin | record.transition → record.patch → account.disable |
| `onboarding.restore` | Restore employee | super_admin, owner, hr_admin | record.transition → record.unarchive → record.patch → account.enable |
| `employee.archive` | Archive employee | super_admin, owner, hr_admin | record.patch → record.archive → account.disable |
| `document.attach` | Attach extracted evidence | hr_admin, employee | blob.link → record.create → record.patch |
| `document.correct` | Correct extracted fields | hr_admin, employee | record.patch → record.patch |
| `document.name_review` | Review document name | hr_admin, operation, hr_approver | record.patch |
| `document.audit` | Run consistency audit | super_admin, owner, hr_admin, employee | record.patch |
| `employee.bulk_create` | Import workbook | hr_admin | bulk.import |
| `request.create` | Request a correction | employee | record.create |
| `request.cancel` | Cancel request | employee | record.patch |
| `request.reject` | Reject request | owner, hr_admin | record.patch |
| `request.approve` | Approve request | owner, hr_admin | record.patch → account.update → record.patch |
| `offer.generate` | Generate offer letter | super_admin, owner, hr_admin | record.create → artifact.render → record.patch |
| `offer.send` | Send offer | super_admin, owner, hr_admin | record.transition → email.enqueue |
| `offer.verify` | Verify offer | super_admin, owner, hr_admin | record.transition |
| `offer.reject` | Reject offer | super_admin, owner, hr_admin | record.transition |
| `offer.withdraw` | Withdraw offer | super_admin, owner, hr_admin | record.transition |
| `offer.expire` | Expire offer | super_admin, owner, hr_admin | record.transition |
| `offer.signed` | Upload signed offer | super_admin, owner, hr_admin, employee | blob.link → record.transition → record.patch |
| `employment.change` | Change employment state | super_admin, owner, hr_admin | record.patch → account.status |
| `workflow.start` | Start configured workflow | hr_admin | workflow.start |
| `workflow.advance` | Advance workflow | hr_admin, operation, employee | workflow.advance |
| `configuration.publish` | Publish company configuration | super_admin, owner | config.publish |
| `configuration.restore` | Restore company settings | super_admin, owner | config.restore |
| `employee.restore` | Restore employee | super_admin, owner, hr_admin | record.transition → record.unarchive → record.patch → account.enable |
| `configuration.publish_document` | Publish settings document | super_admin, owner | config.publish |
| `delivery.resolve` | Resolve uncertain delivery | super_admin, owner, hr_admin | job.resolve |
| `plan.execute` | Review a multi-step plan | super_admin, owner, hr_admin, operation, hr_approver, recruiter, employee | operation.sequence |
| `offer.mark_sent` | Record manually sent offer | super_admin, owner, hr_admin | record.transition → record.patch |
