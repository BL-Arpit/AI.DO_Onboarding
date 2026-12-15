# How the features execute now

| Capability | Declarative operation / generic adapter |
| --- | --- |
| Company and owner setup | tenant.create and account.invite recipe |
| HR, employee and approver invitations | Role-constrained invitation recipes and mail connector |
| Employee CRUD / archive / restore | Generic records, schema validation and state transitions |
| Onboarding | Configured evidence coverage, name guards and checker separation |
| Document extraction | OCR text connector → model interpretation → reviewed evidence operation |
| Corrections and name review | Generic evidence patches and declarative guards |
| Consistency audit | Expression evaluation over current related records |
| Bulk onboarding | Spreadsheet preview and expansion of the configured child recipe |
| Master workbook | Current scoped records and latest evidence fields → spreadsheet adapter |
| Employee requests | Request records, employee-version checks and reviewed patches |
| Offers | Offer record schema, text template, PDF/DOCX connector and configured transitions |
| Signed copies | Scoped blob link and separate verification transition |
| Employment / offboarding | Versioned record patch and account/session connector |
| Workflows and due tasks | Configured step owners, due dates and generic workflow primitives |
| Reporting references | Optional acyclic reference constraints on configured fields |
| Company settings | Reviewed JSON/YAML/Markdown publication and history restore |
| Conversations | Actor/tenant-scoped SQL threads; bounded history sent to the model |
| Context memory | Current record search and optional derived semantic index |
| Google identity | OIDC adapter with state/nonce/PKCE and existing account authority |
| Delivery uncertainty | Persisted queue and explicit reviewed resolution after mailbox checking |
| Migration | Separate-destination data transformation and archival; no old-token execution |

The agent chooses operations; their executable authority comes from installed schemas and recipes. Recipes can compose existing platform primitives. Arbitrary new integrations still require a connector, and deterministic security checks remain outside the model. The runtime does not conceal an old Python application behind its tools.
