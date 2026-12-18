# AI.DO architecture

One FastAPI process serves React, authenticates requests and runs LangGraph in process. The model selects tools. Python controls permissions and commits. Node compiles React only.

```mermaid
flowchart TD
  A[API request] --> B[Session and CSRF]
  B --> C[Chat turn]
  C --> D[LangGraph inference]
  D --> E[Validated tool]
  E -->|Read| D
  E -->|Preview| F[Rollback simulated writes]
  F --> G[Store pending review]
  G --> H[Separate user decision]
  H -->|Confirm| I[Revalidate and commit]
  H -->|Cancel| J[Close review]
  I --> K[SMTP delivery]
```

The first HTTP request ends after review creation. A new authenticated request decides it. See [workflow catalog](WORKFLOWS.md), [API](API_REFERENCE.md), [data](DATABASE.md), [traces](TELEMETRY.md), [deployment](DEPLOYMENT.md) and [troubleshooting](TROUBLESHOOTING.md).
