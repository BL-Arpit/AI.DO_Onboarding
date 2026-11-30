# Data and context rules

Postgres is authoritative for identity, accounts, employee data, configuration and audits. Mongo holds one private conversation per user. Qdrant is a disposable search index, not the master record store.

## Master and subordinate views

`aido_business_context_v2` is the single logical master collection. It contains only allowlisted business-record embeddings and identifier metadata. A server-derived filter produces each subordinate view:
- Super admin and owner: all company business records.
- HR: records belonging to HR and employees in the same company.
- Employee: only records whose user ID is the authenticated employee's ID.

Every view, including the owner's, requires the authenticated tenant ID. No role gets an unfiltered cross-company vector query. These views do not expose other users' private chat messages.

## What is embedded

Only committed current record name, role, employee status, and configured department/designation/skills/joining_date values. Payload: tenant ID, user ID, subject role, entity ID/type and a signature of the current revision. Never raw chat transcripts, document text/images, passwords, tokens, email, phone, PAN/Aadhaar numbers or bank account details. No salary or payroll features are added.

The model's query text is not stored as a vector record. Obvious long numbers/emails are masked before a semantic business lookup. This masking is not a general-purpose guarantee that all free text is non-sensitive; approved query usage is employee-directory/business search.

## Write before indexing

The SQL transaction queues an index job along with the business mutation. A rollback rolls back both. Only after commit does the worker load the current SQL snapshot and embed it. Failed Qdrant work remains in `search_index_outbox`; the bounded retry loop runs every 30 seconds. Drafts and unconfirmed proposals never enter the business index.

A new write increments the queued revision. The worker acknowledges only the exact revision it processed, so a concurrent write cannot silently lose its retry job. Query results are reloaded from SQL, reauthorized, and discarded when their signature is stale. Indexing failure cannot undo a committed account change.

Old private-chat and directory collections are not queried by this build. Raw private chat embeddings are disabled. Existing old vector data is not silently deleted; see deployment instructions for the explicit cleanup command. Mongo messages remain private and are not a factual source for current account names.

## Current facts

The signed-in actor is a separate object from editable accounts. A list of accounts the owner can edit does not identify the owner. Identity reads use current SQL and deterministic text, without an LLM rewrite. Common identity questions work during Groq rate limiting. Free-form planning remains subject to the model's availability and interpretation.

## Database enforcement boundary

This rebuild enforces account/tenant access in authenticated server policy and adds SQL uniqueness constraints. It does NOT enable PostgreSQL row-level security policies or create a separate restricted database login. Do not describe the existing deployment as RLS-protected. Native RLS requires a separate deployment migration, non-owner/non-BYPASSRLS runtime credentials and transaction-local authenticated actor context; it must be tested against the actual PostgreSQL deployment. RLS filters rows, not individual columns. No new salary/bank-column permission model is part of this scope.
