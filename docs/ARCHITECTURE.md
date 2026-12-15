# Runtime boundaries

```mermaid
flowchart TD
  R["React: conversation and schema cards"] --> J["JavaScript platform: identity and generic tools"]
  J --> P["Python: model and tool loop"]
  P --> M["Configured model endpoint"]
  P --> T["Scoped tool endpoint"]
  T --> J
  J --> D["Atomic record store and connector queue"]
```

Python receives an opaque short-lived run capability from the authenticated JavaScript platform. It never receives a database connection, browser session cookie or account password. The capability is not added to model messages. Every tool call resolves the current account/session again; the model cannot choose actor, tenant or role.

The Python loop discovers tool schemas from the platform. A typed tool can compose a multi-step plan with earlier-result references, read current records, inspect an uploaded file, open a view, search context or prepare an installed recipe. There is no confirmation/commit tool exposed to the model. A user confirms through an authenticated CSRF-protected platform request.

Recipes use a small installed vocabulary: record create/patch/transition/archive, account/invitation operations, blob linking, artifact rendering, mail enqueue, configuration publication, bulk expansion and workflow primitives. Workflow states, role-owned steps, guards and document coverage are data. The interpreter does not dispatch to an employee/onboarding Python service.

Planning builds an in-memory projection. Rendering and password preparation happen before the atomic database commit. Confirmation re-evaluates guards and permissions, checks current versions and workspace revision, and commits records, files, account changes, queue entries and proposal consumption together. A changed revision requires a new proposal. Mail is sent only by the committed queue, never inside the model loop or preview.

React retains the original application components and styles. A JavaScript API compatibility layer translates their requests and result cards to the generic tool runtime. Its primary interaction is conversation; schemas provide a manual fallback when a model is unavailable. Uploads and drag/drop create staged inputs rather than silently changing employee records.

Infrastructure remains explicit code. Adding a new external system requires a connector. A schema can compose installed primitives; it cannot make an LLM safely invent and execute arbitrary application code. The package deliberately contains no copied `app/engine`, `app/services` or legacy Python application tree.

## Existing database adapter

`platform/src/legacy-store.js` is the database compatibility boundary. It translates generic tool operations into existing application tables, and creates only namespaced runtime support tables/views. PostgreSQL transactions acquire the same advisory lock as the original application; SQLite uses a serialized transaction and native foreign-key checks. Existing policy rules further restrict installed recipes, including team scopes and field edit masks. Existing company configuration is translated once into namespaced settings. Old conversations, pending actions and delivery queues are preserved in their source tables but are not replayed as new agent sessions or jobs.

The root Dockerfile packages both services. `scripts/start.mjs` runs the Python tool loop on loopback and the JavaScript platform on the host-provided port, sharing a private service capability secret. The platform serves the built React app. No Python database driver is required.

## Production UI and history

The RBAC-vision continuous-chat React entry is retained with the requested white theme and original AI.DO logo. The + menu sends requests to the model, and runtime review cards commit only through the protected proposal API. The account rail is removed; authenticated identity and Sign out are in the top-right header. One stable private ongoing conversation reads original history in place and includes earlier runtime messages. There is no history picker or newly invented navigation layout.

Owner capacity is read from each company's published `access.role_limits` configuration. A null limit is unlimited; positive integers impose a cap. Older configurations inherit the defaults. Configuration publication invalidates pending proposals through the existing tenant revision check. Optional maker separation is configured as `access.require_different_maker`; final self-approval remains forbidden.
