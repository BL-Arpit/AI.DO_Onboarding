# AI.DO update for rbac/workflow

From the repository root with the virtual environment active, run the extracted Install-AIDO.ps1. It backs up replaced files outside the repository, removes four unused modules, installs dependencies and builds the React client. Keep the backup private. No secrets or environment settings are included.

## Preview

Use Employees in the upper left for current permitted rows. The small file button beside it reopens the latest Excel upload in the loaded conversation. Use Open spreadsheet or Open employee table in a saved message for a specific preview. The model can reopen the most recent panel in the latest 40 messages. Only new employee panel events have saved buttons. Excel previews stay read-only.

## Deployment and rollback

Use a backup or staging clone before deploying. Preserve DATABASE_URL and set APP_URL to the HTTPS origin. Keep the existing OLLAMA_BASE_URL ending in /v1. The testing tunnel accepts keyless requests. Use synthetic data because prompts can contain extracted document text. Set FORWARDED_ALLOW_IPS only to verified proxy addresses. The app uses process-local rate limits and MODEL_CONCURRENCY defaults to 4.

Docker runs Alembic before starting Uvicorn. When running directly against an existing workspace, set DATABASE_URL and DATABASE_LAYOUT=existing in the shell and run python agent/migrate.py first. This adds the Python migration ledger and indexes. Duplicate active workflows, duplicate evidence or duplicate linked employee accounts can stop migration. Reconcile duplicates with the data owner. No duplicate records are silently deleted. Restore the prior database backup and source together for rollback. Existing employee and user tables remain authoritative. Python owns new workflows, reviews, audit events and delivery jobs. Historical host tables are retained.

## Policy rollout

Start with POLICY_MODE=shadow for seven days and LOG_FORMAT=json. Review policy_missing events and compare roles with a staging clone. Shadow mode retains the previous fallback when tenant policies are absent. For each tenant without rules, preview with python agent/seed_policy.py TENANT_ID. Review the explicit permissions before adding --apply. This command refuses to overwrite existing rules. After validating access, set POLICY_MODE=enforce or use POLICY_ENFORCE_AT with the UTC Unix timestamp for the approved cutoff. No cutoff is scheduled by installation. Changing live access needs the actual tenant data and rollout date.

## Checks

Run the commands in README.md. CI also checks Ruff, dependency vulnerabilities, coverage and Docker startup. Review generated offers and verify email delivery manually. Stale pending mail is flagged for review at startup and is never automatically resent. No document purge or destructive historical table migration runs during installation.
