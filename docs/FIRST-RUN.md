# First login and clean start

Deploy the update with the reset flags removed. Every workspace without a completed setup will open the setup message on its next sign-in. No previous records are deleted during deployment.

## Start over if needed

1. Back up PostgreSQL. Check that SUPER_ADMIN_EMAIL belongs to the enabled super admin of the workspace you intend to clear.
2. Run the following from the project root using the same environment as the deployed service to preview affected records.

    python agent/reset_db.py

3. To proceed, generate a new ID in Windows PowerShell.

    "reset-" + [guid]::NewGuid().ToString("N")

4. Set AIDO_RESET_CONFIRM to PURGE_KEEP_SUPER_ADMIN and AIDO_RESET_ID to the generated value in Render. Redeploy with DATABASE_LAYOUT set to existing.
5. Check the startup logs, then remove both flags and redeploy. Reusing an ID will skip the reset.

The reset runs during migration. It removes the selected workspace's other users, employee and onboarding records, chat history, sessions, files, invitation jobs, reviews and saved company settings covered by the reset script. It keeps the super admin, tenant ID, policy tables and reset history. It does not erase every legacy table, external stores, backups or previously sent emails.

## Send the setup message

Sign in as the super admin and replace the bracketed text in the chat. The template lives in config/first-run.md. Keep the field labels. List one or more owners and HR admins, up to 30 people total. Use an email different from the super admin's. For existing users use their exact registered names, roles and email addresses. Existing matching accounts receive no duplicate invitation.

An owner can finish a workspace with no resident super admin by listing their own account and adding HR administrators. A new owner requires the super admin.

Review and press Confirm setup and invite once. New accounts require configured outbound email. The app commits the company profile, accounts and invitation jobs together. Delivery happens afterward. Check delivery status before resending. Pending invitations do not block access. Signing out before submission leaves setup incomplete and discards unsent edits.

After setup, use the normal company settings and approval workflow to make changes. Do not reset just to edit a company name.
