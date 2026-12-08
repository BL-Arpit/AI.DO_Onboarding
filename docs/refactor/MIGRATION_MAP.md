# Migration map

| Old boundary | New boundary |
|---|---|
| Intent/planner modules | app/agent strict bounded loop, default-OFF FEATURE_AGENT_V2 |
| Code-defined metadata | app/engine catalog and two-file compiler |
| Role tuples | compiled policy_rules plus immutable guardrails |
| Mongo proposals / feature_confirmations | additive pending_actions and action registry |
| Inline background work | leased SQL jobs with idempotency |
| Hardcoded list/export columns | compiled meta_views and one query compiler |
| Raw MD editor | guided Config Studio and impact preview |

Tier B cutover requires complete shadow equivalence; no module meets that gate at the initial checkpoint.

## Actual implementation boundaries

| Boundary | Added implementation | Cutover status |
|---|---|---|
| Conversation entry | services/agent_entry.py → agent/loop.py, client.py, tools.py | Opt-in only; old structured actions rejected on V2 |
| Authoring and compile | engine/documents.py, configuration.py, catalog.py | New Studio/form/list only; legacy propagation incomplete |
| Policy | engine/policy.py + platform_guardrails.yaml | Account seed matrix matches; retained services still have legacy checks |
| Generic mutation | engine/actions.py, modules.py, accounts.py | Selected actions only; old routes retain contracts |
| Jobs / invitation delivery | engine/jobs.py, delivery.py | Worker enabled only with V2; Google feature schema remains separately gated |
| Workflow / org / history | engine/workflows.py | Basic engine; escalation/delegation/as-of UI not implemented |
| Sheets | engine/query.py, views.py, CatalogWorkspace.jsx | Paged prototype; old viewer retained |
| Config editing | ConfigStudio.jsx | Guided/raw preview + publish/undo; offer editing and mapping UI incomplete |
| New roles in session | core/auth.py, PostgreSQL role check | Catalog roles in V2; old behavior when off |
| Leave / bulk / general attachments | No replacement | Not implemented; no production claim |
