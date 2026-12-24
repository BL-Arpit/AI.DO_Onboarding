# Company setup

Use the first screen after sign-in or reopen Company setup as an owner or super admin. On initial setup an owner can start if there is no resident super admin. Use a super admin to add owners and an owner for subsequent HR invitations.

## Five editable steps

1. Enter company details and define departments, locations, job titles and reporting order.
2. List the owners and HR accounts. Enter a name and email separated by a vertical bar. A single HR admin can review and approve. Leave the verifier blank or repeat the same name and email to invite only once. Enabling owner-managed HR grants all owners HR operations for employee records, onboarding and documents, subject to existing policy. Stakeholder notes confer no access.
3. Define extra employee fields and optional tables. Departments come from step 1.
4. Set document types, minimum counts and letter templates.
5. Choose deadlines and independent approval. Independent approval needs two distinct HR-capable accounts. Employees cannot approve their own onboarding.

Select any step directly. The browser keeps a draft in session storage scoped to the account, workspace and settings revision. Refreshing the same tab restores it. Closing the tab can discard it. Sign out from the wizard to clear the draft. Existing accounts remain active if omitted. Use account management for removals.

Review shows all five sections. Optional instructions can propose new tables or employee fields. Only this action uses the configured model. Standard preview validates the draft and lists new invitations without provisioning. Editing invalidates the preview. Approve and save validates again, commits the configuration and queues invitations. Delivery occurs after commit and requires a configured mail sender.

## Tables and rules

Employee fields use text values. Name, email and phone are standard. Put other fields under required or optional columns. Required fields are checked on normal employee creation. The approved nine-person Google migration remains a separate path. Existing employee data is retained. The employee drawer uses configured columns. New deadlines apply to future onboarding workflows. The different-person rule uses the existing onboarding transition.

To add a service table, replace Table: None with a line like this.

    Table: equipment | employee_id text, asset_tag text, issued date, returned yes_no

Specify up to 20 tables and 100 columns per service table. Every generated table has a record_id primary key. Use lowercase names up to 29 characters. No SQL, formulas, foreign keys or executable instructions are accepted as schema definitions. Tables are named aido_co_<tenant hash>_<name>. The employee table stores configured fields alongside the platform record. Legacy installations keep the standard employee columns in their original table. Extra tables are empty structures for future integrations. Listing a future service does not create an API or grant access.

Edits can add tables and columns. Leave existing names and types intact. Reopen the editor if another administrator changed the configuration. Do not rename or delete live columns through Markdown.

## Letters

Choose No and Generic independently for the offer and approval formats. For custom wording, choose Yes and supply one line using literal \n for line breaks. Offer placeholders include {{company.name}}, {{company.signatory}} and {{record.employee_name}}. Approval wording is stored for future use. No approval letter is generated. Review generic wording before business use.

## Optional destructive reset

No reset is needed to edit the company. Back up PostgreSQL first. Verify SUPER_ADMIN_EMAIL. Preview from a shell with the same database environment using python agent/reset_db.py. The reset removes this tenant's registered generated tables, operational data, other users and company settings. It retains the super admin, tenant identity, policies and reset ledger. It does not erase external storage, sent emails or backups.

For an intentional reset generate a fresh ID in PowerShell with "reset-" + [guid]::NewGuid().ToString("N"). Set AIDO_RESET_ID to that value and AIDO_RESET_CONFIRM to PURGE_KEEP_SUPER_ADMIN. Redeploy once, verify the logs and remove both variables before the next deployment.
