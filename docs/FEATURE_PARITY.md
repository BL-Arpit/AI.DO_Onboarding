# Feature restoration evidence

The full older Python/React source was used as the base, rather than extending the compact rewrite. Every original Python source module and every original backend/UI test remains in the package. The only deleted baseline assets are the unused keyword-intent data files (`config/intents.json`, `config/intent_examples.txt`, `model/onboarding_intents.npz`). The OCR classifier and its labels remain.

| Capability | Implementation | Verification |
| --- | --- | --- |
| Company → owner → HR → employee | Setup, account actions, authentication | Full role chain and setup flow tests |
| Model-selected reads and changes | Python agent loop, context, tools and client | Native tool replay and restoration tests |
| Confirm/cancel, stale records, actor binding, replay protection | Shared action engine | Engine and flow tests |
| Tenant/employee access and private fields | Policy/query engine | Policy equivalence, injection and scope tests |
| Private conversation history | MongoDB repository and conversation API | Flow tests use mongomock |
| Tesseract OCR | Extraction pipeline and local OCR adapter | Real OCR of a synthetic PAN image |
| Google Vision OCR | Cloud OCR adapter | Mock response through actual extraction pipeline |
| Upload staging, corrections and name checks | Record actions and attachment API | Records and name-policy tests |
| Bulk Excel onboarding | Excel service and record actions | Invalid rows, confirmed import and idempotency tests |
| Master Excel download | Master workbook service and React record view | Extracted PAN column, employee denial and UI download-link tests |
| CSV/XLSX sheets | Catalog views and query engine | 50,000-row export, archived-column and UI pagination tests |
| Configuration studio | Configuration compiler and React editor | Stable IDs, publication, archive/restore and UI tests |
| Requests and corrections | Scoped request actions | Employee request then HR confirmation tests |
| Offers and signed copies | Offer services and domain adapters | Generation, queued delivery, signed copy and revision/review tests |
| Offboarding and employment | Versioned employment actions | Revoked access, restore and renewed review tests |
| Workflows and task queue | Workflow and delivery engines | Workflow, idempotency and compensation tests |
| Gmail and Google sign-in | Delivery and OIDC adapters | Mock delivery/claim/identity tests; live credentials not used |
| Context memory | Embeddings, Qdrant adapter and search_context tool | Optional schema/no-index behavior checked; live Qdrant/encoder not exercised |
| Older database migration | Existing preservation migrations | SQLite and real local PostgreSQL: fresh, known legacy, partial and unknown layouts |

## Limits of the evidence

The full feature implementation is included. Synthetic tests do not prove account-specific live services or every possible document/layout. Gmail, live models, Google OAuth, cloud Vision and Qdrant require configuration and deployment checks. Conversation tests use mongomock. Docker/Compose were prepared but were not started here. React tests use jsdom; the production frontend compiles, but no real-browser acceptance suite was run.

Domain parsing and persistence adapters remain Python code. Company defaults, prompts, tool schemas, aliases and seed policy are extracted into deployment/published configuration. The LLM does not replace transaction validation or implement arbitrary new capabilities from a schema alone.
