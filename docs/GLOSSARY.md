# Glossary

- **Agent Loop (`run_agent_v2`)**: The bounded LLM tool-calling loop in `app/agent/loop.py` that plans actions, runs authorized read tools, and returns write proposals.
- **Catalog (`app/engine/catalog.py`)**: The 12 metadata tables storing compiled company fields, document rules, workflow steps, list views, and policy rules.
- **`company.md`**: Plain-Markdown configuration file authored by non-technical users to define company info, employee fields, documents, onboarding steps, lists, and offer letter signatories.
- **Confirm Token**: A server-issued token bound to `(plan_hash, user_id, tenant_id, role_snapshot, expiry)` required to execute any write proposal.
- **Dry Run**: A preview computed before confirmation showing the exact affected-row count, sample rows, and what will not change.
- **Idempotency Key**: A unique key attached to each saga step so retries never duplicate writes or side effects.
- **Job Queue (`app/engine/jobs.py`)**: A DB-backed background job table and in-process worker for emails, document generation, reminders, and SLA escalations (no Celery/Redis).
- **Platform Guardrails (`app/policy/platform_guardrails.yaml`)**: Non-editable, repo-level security invariants (tenant isolation, super-admin protection, PII audit, confirmation for destructive actions). Compilation fails if any MD file tries to override them.
- **Proposal**: A validated, non-executed write plan returned by write tools, rendered in the UI as a Confirm/Cancel card.
- **`rules.md`**: Plain-Markdown authorization file defining roles, visibility tables, change permissions, and approval chains, compiled into `policy_rules`.
- **Saga**: A multi-step ordered execution plan where each step is transactional and idempotent, stopping on the first failure and reporting the exact state reached.
- **Turn Trace**: A per-turn record of messages, tool calls, tool results, and plan hashes stored for debugging and replay.
