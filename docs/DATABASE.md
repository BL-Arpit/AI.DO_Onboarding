# Database boundaries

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
