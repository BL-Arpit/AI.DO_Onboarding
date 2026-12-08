# Delete ledger

| Item | Evidence | Decision | Source |
|---|---|---|---|
| Old chat/employees/imports/week2 APIs | Unmounted but retained tests import/call them | Not proven Tier A; port tests first | ad1f0e4 |
| Old Provider/model_config/models.toml | tests/test_providers reads it; Settings still loads it | Retain until replacement assurance | ad1f0e4 |
| Old frontend fallback/workspace copy | Already absent upstream | No duplicate deletion | cleanup-groq c58e517 |
| check_config.py | Already live Groq checker | Brief claim stale; adapt V2 validation later | ad1f0e4 |
| Tier B routing | Live API import and golden tests | Retain until complete shadow equivalence | ad1f0e4 |

No deletion is proven safe merely by an unmounted route. No runtime deletions have occurred at this checkpoint.

## Implementation commit decision

Deleted runtime lines: **0**. Tier B replacements are additive and default off.
The implementation commit is the first commit containing `app/agent/loop.py`;
resolve its exact hash with `git log --format=%H -- app/agent/loop.py`.

| Candidate group | Proof reviewed | Deleted lines | Replacement / port status |
|---|---|---:|---|
| app/api/{chat,employees,imports,week2}.py | Imports in retained tests and baseline failures; unmounted is insufficient | 0 | No full golden port |
| app/chat/{service,providers,demo,context,tool_retrieval}.py; schemas/chat.py; chat_memory.py | Import graph and retained test references | 0 | New app/agent additive; shadow incomplete |
| config/models*.toml, model_config, old intent/model files | Config/test readers remain; vulture alone not proof | 0 | Environment client added; old readers retained |
| Static fallback / Docker copy | Already repaired upstream; actual Docker/root inspected | 0 | No change needed |
| Old UI/build outputs and root notes | Not independently proven dead across old tests/deployment | 0 | React rebuilt; no speculative deletion |
| Legacy route preview/confirm pairs and policies | Existing public contracts and live handlers | 0 | Shared V2 pipeline added; wrapper migration pending |
| Tier B planner/rules/model layers | Mounted old default and golden imports | 0 | Keep until every shadow state/status comparison matches |

Evidence: `verification/import-graph.json`, `vulture-baseline.txt`, baseline test
log, and `CURRENT_FLOW.md`. No assertion or live test was removed to manufacture a
Tier A result. Generated role-play files touched by old tests are restored rather
than committed as new live-model findings.
