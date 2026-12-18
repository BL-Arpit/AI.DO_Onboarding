# One-time SQL reset

Use the current Dockerfile on the refactored Python project. Keep the employee workbook outside Git. Back up PostgreSQL and stop writes first. The migration step runs before the new service starts. Leave custom start overrides empty. Install the code with both reset variables removed, then set both for one deploy.

- AIDO_RESET_CONFIRM=PURGE_KEEP_SUPER_ADMIN
- AIDO_RESET_ID=reset-689cb07cad344a64baebaffdd1a7a2af

Only the enabled super_admin matching SUPER_ADMIN_EMAIL is kept in its SQL tenant. Current credentials and Google binding are preserved. BOOTSTRAP_EMAIL is ignored. Missing or ambiguous matches stop the reset. To preview without writes, run python agent/reset_db.py in the configured environment. Remove both variables after successful deployment. An already committed ID is ignored. Never generate the ID at startup.

The transaction deletes other tenant user accounts, sessions, employee profiles and documents, offers, onboarding activity, Python configuration overrides, messages, approval history, jobs and application audit records. It retains tenant and policy definitions, SQL schema, migration and reset ledgers, and unrelated tenants. External MongoDB and Qdrant data are untouched. Legacy conversation import is suppressed for the reset tenant. This is not a physical erasure of backups or external stores.

After signing in, restore the owner and HR admin through the invitation flow. Upload BridgeLabz-Google-9.xlsx unchanged as HR admin. Check all nine emails, close the preview if needed and select Confirm in chat. The application will create active employee profiles and queue passwordless welcome links. Duplicate accounts block the entire batch. Only a matching verified BridgeLabz Google Workspace account can sign in. No temporary password is sent for the nine employees.

SMTP_HOST and SMTP_FROM select ordinary SMTP. Otherwise Gmail SMTP uses the existing GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET, GMAIL_REFRESH_TOKEN and INVITE_FROM. Set GMAIL_USER to the authorized mailbox if the From address is an alias. Gmail SMTP OAuth requires https://mail.google.com/ scope. Check delivery jobs before retrying. No emails are sent by the reset.
