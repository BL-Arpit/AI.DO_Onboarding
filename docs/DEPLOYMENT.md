# Render deployment

This is the complete Groq + Google Vision build. Push its contents to your existing deployment branch, preserving existing environment values. The Dockerfile does not download or load SmolLM chat weights.

Keep `DATABASE_URL`, Mongo, Qdrant, Google Vision, Gmail OAuth, `APP_SECRET`, `SUPER_ADMIN_EMAIL` and `SUPER_ADMIN_PASSWORD`. Keep `CHAT_PROVIDER=groq` and the Groq model/key you already use. No salary configuration is needed.

Optional new variable: `QDRANT_CONTEXT_COLLECTION=aido_business_context_v2` (this is the default). Keep a dedicated collection name; never reuse a legacy collection with a different vector dimension.

Startup adds the SQL outbox and migration marker and single-owner/super-admin partial unique indexes. Current records are queued once for safe reindexing; no employee/account records are deleted. If old data has duplicate owners or super admins in one registered tenant, uniqueness creation will fail: inspect and deliberately reconcile that data instead of bypassing the constraint. This build does not enable PostgreSQL RLS.

Existing default/bootstrap accounts remain if you configured them. To start with only your configured super admin, remove dummy `BOOTSTRAP_PASSWORD`, `TEST_HR_EMAIL`, `TEST_HR_PASSWORD` and follow the separately authorized reset process. Do not purge merely to install this build.

The built-in retry worker handles indexing failures. A manual backfill/retry is also available from the project root:

```bash
python -m scripts.reindex_context
```

New chats never embed raw conversation text. Old Qdrant collections remain stored but unused. To explicitly remove those old index copies without deleting SQL/Mongo records:

```bash
python -m scripts.clear_legacy_vectors --confirm DELETE_LEGACY_VECTOR_INDEXES
```

This targets ONLY `QDRANT_CHAT_COLLECTION` and `QDRANT_COLLECTION` (their legacy defaults), never the new business-context collection. It permanently removes those vector copies; no account or conversation record is removed. Do not run it if other applications share those collection names. The script is provided; it has not been run against your cloud service.

SQL/Mongo/Qdrant services remain separate managed services. “One master and subordinate vector views” means filtered logical views, not additional Qdrant deployments. No new paid infrastructure is provisioned.
