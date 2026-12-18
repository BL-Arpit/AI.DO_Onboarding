# AI.DO workflow and ownership

The root Docker image runs a single Render service. Node serves the React build and manages authorization, data and writes. FastAPI runs a LangGraph graph per turn over a private loopback connection. One model is selected per turn. No model receives database credentials or a commit tool.

## Execution

```mermaid
flowchart TD
  A[Authenticate and acquire thread lease] --> B[Load recent history and review state]
  B --> C[Select provider and tools]
  C --> D[Infer]
  D --> E{Model output}
  E -->|Answer| F[Save messages and release lease]
  E -->|Tool calls| G[Validate schema and permissions]
  G --> H{Tool result}
  H -->|Read| D
  H -->|Proposed changes| I[Save proposal and return review card]
  I --> F
  D -->|Limit or provider error| F
  I --> J{User decision}
  J -->|Confirm| K[Revalidate scope and commit transaction]
  J -->|Cancel| L[Invalidate proposal]
```

## Persistence and failure boundaries

The Python graph is transient. SQL stores conversation messages, upload records, proposals and outcomes. Reopening a conversation rehydrates pending, completed, cancelled and expired cards from actor-scoped rows. A proposal expires after 15 minutes. Reloading an interrupted inference does not resume a partially executed Python node. A user must retry after a lost request. Existing version checks and transaction boundaries remain authoritative.

A multi-step change uses propose_plan and one review. An approval applies the stored operation through the platform. External delivery runs through the existing job mechanism. A connection failure before model inference can retry once within the same deadline. The agent never retries a tool mutation. No automatic provider fallback sends context elsewhere.

## Adding a capability

1. For a new business operation, start with config/blueprint.json and its role, input schema and effects. Reuse discover and propose_operation when possible.
2. For a genuinely new tool add its contract to platform/src/registry.js and implement permission checks and execution in platform/src/tools.js. Keep database writes behind review. Add a test for unauthorized input and stale versions.
3. Keep model-specific wire details in agent/providers.py. The context builder narrows only exact simple read intents. Ambiguous and multi-step requests retain the complete tool catalog. Recent messages and bounded excerpts are drawn from persisted conversation history. Read caching lasts one turn.
4. Render structured cards in frontend/src/vision-results.jsx. The transport adapter preserves the existing client API during migration.

## Observability

Set TELEMETRY_ENABLED=false to disable the new JSON events. Render stdout receives workflow events with attempts, retries, tool count, cache hits, status and elapsed milliseconds. Completed graph runs also report steps and token counts. Token numbers are estimates when the provider omits usage. Request events contain the action category, status code and duration. HTTP 200 can include a model error, so monitor workflow status separately. These events exclude prompts, documents, tool arguments, tokens used for authentication and user IDs. No external monitoring service is required.
