# AIDO operations

Run the tests in the root README before release. Deploy the frontend and backend together. Keep reset flags unset during a normal deployment. No new migration is required for the chat and command changes.



## Deployment and rollback

Use a backup or staging clone before deploying. Preserve DATABASE_URL and set APP_URL to the HTTPS origin. Keep the existing OLLAMA_BASE_URL ending in /v1. The testing tunnel accepts keyless requests. Use synthetic data because prompts can contain extracted document text. Set FORWARDED_ALLOW_IPS only to verified proxy addresses. The app uses process-local rate limits and MODEL_CONCURRENCY defaults to 4.

Docker runs Alembic before starting Uvicorn. When running directly against an existing workspace, set DATABASE_URL and DATABASE_LAYOUT=existing in the shell and run python agent/migrate.py first. This adds the Python migration ledger and indexes. Duplicate active workflows, duplicate evidence or duplicate linked employee accounts can stop migration. Reconcile duplicates with the data owner. No duplicate records are silently deleted. Restore the prior database backup and source together for rollback. Existing employee and user tables remain authoritative. Python owns new workflows, reviews, audit events and delivery jobs. Historical host tables are retained.

## Policy rollout

Start with POLICY_MODE=shadow for seven days and LOG_FORMAT=json. Review policy_missing events and compare roles with a staging clone. Shadow mode retains the previous fallback when tenant policies are absent. For each tenant without rules, preview with python agent/seed_policy.py TENANT_ID. Review the explicit permissions before adding --apply. This command refuses to overwrite existing rules. After validating access, set POLICY_MODE=enforce or use POLICY_ENFORCE_AT with the UTC Unix timestamp for the approved cutoff. No cutoff is scheduled by installation. Changing live access needs the actual tenant data and rollout date.


## Database boundaries

SQLAlchemy reflects existing users and employees. Existing mode requires both. SQL writes for a reviewed operation use one transaction. A preview uses a nested savepoint which is rolled back. Optimistic versions guard employee edits.

| aido_py_ table suffix | Purpose |
|---|---|
| sessions, oauth, identities | Login state, Google verification and account linkage |
| threads, messages | Private chat history and active turn lease |
| records, settings | Business records and versioned company configuration |
| files | Uploaded bytes, extracted text and digest |
| reviews | Actor-scoped 15-minute approvals. The existing JSON payload stores origin_trace |
| audit, jobs | Business audit entries and mail status |

No trace table or schema migration is required. Historical messages may seed a new thread from earlier SQL or optional MongoDB. Older approval tokens are never restored. Keep production data out of tests and logs.

## Trace a request on Render

The default LOG_FORMAT=pretty prints a grouped report for each completed API request. LOG_FORMAT=compact prints one line per request. LOG_FORMAT=json preserves individual JSON spans for log analytics. LOG_LEVEL=INFO shows all reports. WARNING hides successful reports, and ERROR shows request or workflow failures only. Level filtering applies to pretty and compact. TELEMETRY_ENABLED=false disables all three.

Pretty timestamps use IST. Execution rows include child time, so do not sum them. Database totals sum directly attributed SQL counters across all spans. A warning indicates a child error even if the overall workflow completed. Render may display each line separately. Use compact for busy services.

### Find a request in JSON mode

1. In browser Developer Tools open Network. Select an API call and copy the X-Trace-ID response header.
2. Search the Render logs for that ID. Find event=request and follow parent_span_id to span_id. Children finish first. Durations include nested work, so do not add them together.
3. For a review, search review_ref to find both preview and decision. The decision also contains origin_trace when the preview was traced. For uploads, file_ref links staging to subsequent reads.
4. Check event=workflow even on HTTP 200. A model failure may be returned as a conversational response.

| Field | Meaning |
|---|---|
| trace_id, span_id, parent_span_id | Server-generated request and nested operation identifiers |
| started_at, duration_ms | UTC start and monotonic elapsed time |
| outcome, error_type | Span result and exception class, without exception messages |
| route, http_status | Endpoint template and HTTP result |
| db_count, db_ms, db_errors | SQL cursor calls, elapsed time and failures directly attributed to the span. Missing counters mean no recorded queries |
| provider, attempts, retries, tokens | Model counters per workflow. Tokens may be estimated when provider usage is absent |
| tools, cache_hits, steps | Tool requests, reused reads and inference steps |
| operation, command, tool | Controlled identifiers from the application catalog |
| decision, delivery | Confirmation or cancellation and SMTP outcome |

Logs go to stdout. No external collector or extra inference calls are required. The request timer includes background work that finishes after the response is sent. A successful preview does not establish a commit. Verify the review transaction separately. SMTP acceptance does not confirm inbox delivery.

These custom events omit prompts, answers, document text, filenames, SQL, bind values, credentials and raw record identifiers. Restrict access to logs. Other infrastructure logs have separate controls. TELEMETRY_ENABLED=false disables these events and the trace header. This is application-level JSON tracing, without OTLP export or automatic cross-service propagation.

## Troubleshooting by trace

| Symptom | Check | Action |
|---|---|---|
| Missing trace | Check /api/features, deployment commit and TELEMETRY_ENABLED | Static assets and /health are excluded. Check the response header in Network |
| 401 or 403 | auth.session, auth.login or request status | Renew the session and verify origin, CSRF and role permissions |
| OAuth failure | oauth.start and oauth.callback | Check the registered callback and active account. Never share callback query parameters |
| Slow chat | Compare model.call, graph.execute and db_ms | Verify provider connectivity or investigate slow queries without logging inputs |
| 429 | provider_http_status versus request http_status | Distinguish provider quota from application throttling |
| Upload rejected | document.stage, document.extract and ocr.command | Verify file size, supported format, Poppler and Tesseract |
| 409 at confirmation | review_ref and review.decision | Refresh the record and check for a previous commit before preparing another review |
| Unknown delivery | mail.send and job status | Check the mailbox before resending. A completed transaction can precede email failure |

## One-time SQL reset

Use the current Dockerfile on the refactored Python project. Keep the employee workbook outside Git. Back up PostgreSQL and stop writes first. The migration step runs before the new service starts. Leave custom start overrides empty. Install the code with both reset variables removed, then set both for one deploy.

- AIDO_RESET_CONFIRM=PURGE_KEEP_SUPER_ADMIN
- AIDO_RESET_ID=reset-689cb07cad344a64baebaffdd1a7a2af

Only the enabled super_admin matching SUPER_ADMIN_EMAIL is kept in its SQL tenant. Current credentials and Google binding are preserved. BOOTSTRAP_EMAIL is ignored. Missing or ambiguous matches stop the reset. To preview without writes, run python agent/reset_db.py in the configured environment. Remove both variables after successful deployment. An already committed ID is ignored. Never generate the ID at startup.

The transaction deletes other tenant user accounts, sessions, employee profiles and documents, offers, onboarding activity, Python configuration overrides, messages, approval history, jobs and application audit records. It retains tenant and policy definitions, SQL schema, migration and reset ledgers, and unrelated tenants. External MongoDB and Qdrant data are untouched. Legacy conversation import is suppressed for the reset tenant. This is not a physical erasure of backups or external stores.

After signing in, restore the owner and HR admin through the invitation flow. Upload BridgeLabz-Google-9.xlsx unchanged as HR admin. Check all nine emails, close the preview if needed and select Confirm in chat. The application will create active employee profiles and queue passwordless welcome links. Duplicate accounts block the entire batch. Only a matching verified BridgeLabz Google Workspace account can sign in. No temporary password is sent for the nine employees.

SMTP_HOST and SMTP_FROM select ordinary SMTP. Otherwise Gmail SMTP uses the existing GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET, GMAIL_REFRESH_TOKEN and INVITE_FROM. Set GMAIL_USER to the authorized mailbox if the From address is an alias. Gmail SMTP OAuth requires https://mail.google.com/ scope. Check delivery jobs before retrying. No emails are sent by the reset.
