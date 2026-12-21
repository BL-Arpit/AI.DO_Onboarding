# Company setup

Extract the patch at the repository root. Keep both AIDO_RESET variables unset during deployment. This patch includes the previous first-run update. The database user needs permission to create and alter tables. Production requires the existing users table and a working super admin login. No existing employees table is required. AI.DO uses platform tables for identity, reviews, file storage and workflow state.

## Set up or change a company

Open the first chat after signing in. A workspace that completed the earlier setup can use **+ → Company setup**. Only the super admin or owner can reopen the editor. An owner can run initial setup when there is no resident super admin. Use distinct email addresses. Initial provisioning requires at least one owner, one HR administrator and one HR verifier. The verifier uses the existing hr_approver role. Subsequent invitations follow normal permissions. Use the super admin for new owners and an owner for HR staff. Account removals and role changes use account management.

Fill in the six sections of config/first-run.md. Copy a person or table line to add more. The reporting order is descriptive and does not grant permissions. Choose Review structure to read your message, then Approve and save. The server validates the message, records the approval and creates the tables and invitations in one transaction. New invitations require outbound email settings. Email delivery starts after commit. It can fail independently. Existing matching accounts receive no duplicate invitation.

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
