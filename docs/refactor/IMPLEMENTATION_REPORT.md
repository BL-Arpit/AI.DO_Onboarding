# Agent V2 implementation and cutover report

Date: 8 December 2026. Branch: `refactor/agent-v2`. Base: `rbac-config` at
`ad1f0e4`. Pre-change flow/ledgers were committed as `3a14c58` before runtime work.

**Status: experimental implementation; full migration is incomplete.**
`FEATURE_AGENT_V2` remains off by default. No deployment, default flip, force push,
or Tier B deletion was performed. The required shadow gate is not clean.

## What changed

- Added a bounded native-tool LLM client and generic loop, using environment-only
  credentials/model/base URL. No intent phrases or regex routing in `app/agent`.
- Added additive catalog storage, current-policy seeding, two-document compiler,
  immutable versions, impact counts, archive/restore, typed conversion dry runs,
  and seven-day undo through the same publish path.
- Added compiled authorization, tenant/self/team scopes, per-row field masks,
  protected system fields, SQL query compilation and contact/private-read audit.
- Added a registry and shared propose/confirm/cancel service. Tokens are hash-stored
  and bound to actor, tenant, role, policy, plan, expiry and selected row revisions.
  Dependent steps use earlier results; writes remain absent until confirmation.
- Registered employee create/update/archive, account contact correction, compiled
  invitation roles, company rename/config publish, workflow start/advance and
  existing offer generation. Registered actions do not cover the whole old flow.
- Added basic reporting-tree, history, workflow task, domain-event and leased-job
  services. Invitation delivery reuses existing Google claims when that feature is
  enabled. Credentials and raw links are absent from outbox payloads.
- Added guided/raw Config Studio, generic confirmation/result cards, a catalog
  employee-create form, paged catalog lists, and shared safe CSV/XLSX export.
- V2 authentication accepts catalog roles; other feature APIs keep their existing
  checks. PostgreSQL uses a length-bound role constraint in V2. Real PostgreSQL
  integration remains unverified.

## Concrete defects found and fixed during this work

| Defect | Change and regression coverage |
|---|---|
| A retained list resurrected a hidden field | Resolve list columns against active and archived stable identities; 1,000-edit retention test |
| Renaming a hidden detail could create a second field/key | Guided rename resolutions plus stable list resolution; archive/relabel/restore test |
| Publishing archived the account field catalog | Reactivate account metadata on upsert; post-publish account query test |
| New export bypassed formula protection | Reuse existing safe export helper; 50k-row CSV case with `=SUM(...)` |
| Employee could attempt another employee's workflow | Re-authorize the workflow's actual employee before advancement; denied test |
| Model summary failure hid a committed typed confirmation | Preserve authoritative action-result card; confirmed-write/503 replay |
| Delivery retry could overwrite an activated account's password | Skip activated accounts; unchanged-hash/no-mail regression |
| Account contact edits incremented employee revision multiple times | One linked-row update; old/new name+phone shadow state comparison |
| New employee email edits retained existing sessions | Revoke linked sessions and increment account revision |
| UI card confirmation left stale pending state in the next turn | Reconcile SQL plan outcome before building context; exclude completed-plan transcript history |
| Concurrent first access could duplicate the initial catalog | Acquire write lock and recheck before seeding; twelve-call concurrent test |
| Trace access survived policy changes | Bind trace reads to saved catalog version and actor role; audit access |

## Verification and evidence

Commands and raw results are under `verification/`. All ordinary tests block real
HTTP; native model replies use `httpx.MockTransport`. A clean virtual environment
was installed from `requirements.lock`; `pip check` reported no broken dependencies.

- Baseline: **323 passed, 25 failed** (`baseline.txt`). These failures already
  existed before the change, mainly in retained tests for unmounted/older APIs.
- Full-suite checkpoint: **345 passed, 25 failed, 1 skipped** (`after.txt`). The
  failed test IDs match the baseline; assertions were not weakened.
- Final full-suite checkpoint: **349 passed, 25 failed, 2 skipped**
  (`final-suite.txt`). Failure IDs match baseline exactly (`summary.json`). The
  final concurrent-seed and UI-reconciliation additions were then verified in the
  focused V2 suite.
- Final V2: **28 passed, 2 explicitly skipped** (`agent-v2.txt`); final engine
  invitation/schema run: **14 passed** (`engine-final.txt`).
- Final V2 and full-suite results are recorded in `agent-v2.txt`,
  `engine-final.txt`, and `final-suite.txt`; use the final verification summary for
  the latest counts. An earlier intermediate invitation test failure is superseded
  by the corrected feature-flag/schema tests.
- Property coverage: 50 generated injection strings; invariant SQL text and tenant
  predicate. A deterministic **1,000-edit** sequence checks retained data, stable
  Markdown round trips, catalog/list consistency and employee self reads after
  each publish. This is a read golden after every publish, not a full invitation,
  OCR, offer and Google onboarding replay after every edit.
- Scale: **50,000 rows** exported with formula protection, employee isolation and
  an already-open view losing an archived column immediately.
- Frontend: **23 passing tests** and successful production build. New tests cover
  custom-field form rendering, proposal-only submission and allowed-column paging.
- Browser: opt-in Playwright test exists. Execution failed because the installed
  Chromium launcher points to a missing binary; browser download returned HTTP
  403. **No successful real-browser acceptance or two-minute usability claim.**
- Live model: explicit `RUN_AGENT_V2_LIVE=1` evaluation exists, with four isolated
  role turns and a pass-rate report. It was **not run**: no usable key was loaded
  privately in the current environment. No current Groq/Qwen availability claim.

Shadow comparison: `verification/shadow.json` records matching primary account and
employee state for HR name/phone correction, and **seven unmatched scenario groups**.
`scripts/shadow_agent_v2.py` deliberately exits 2 while those gates remain open.
This is a partial comparison, not a full DB or full chat parity certification.

## Assumptions and contradictions verified against the tree

1. `cleanup-groq` (`c58e517`) is an ancestor of the supplied `rbac-config`, not an
   alternative implementation to merge blindly. Existing fixes were retained.
2. The old API modules are unmounted but are imported by retained tests. They do
   not meet the stated no-live-reference Tier A test. No deletion was justified.
3. The root frontend-not-built 503 and Docker React build were already present.
   The alleged index-to-workspace copy was absent. No duplicate repair was needed.
4. `scripts/check_config.py` already checked the live Groq configuration. The
   description of it as a dead model checker was stale.
5. Current defaults require Name, Email and Phone, PAN/Aadhaar and one bank proof,
   and draft/submitted/onboarded stages. The supplied expanded starter adds fields,
   documents and roles; it cannot also exactly reproduce today's defaults. The
   runtime seed and Reset to simple preserve actual defaults.
6. Current policy grants company rename to super admin, not owner. The seed keeps
   that behavior. A new owner rename policy needs a deliberately reviewed grant
   and compatible publish authorization; it is not silently added.
7. Current role names are super_admin, owner, hr_admin and employee. Manager is a
   V2 catalog extension, not an existing baseline permission.
8. `pending_actions` already exists. Migration adds columns rather than replacing
   it. The existing JSON employee metadata column is reused.
9. No arbitrary code/SQL executes from either authoring document. Free-form rule
   sentences require reviewed normalization; they are not silently permissions.
10. Configuration versions live in SQL as the two Markdown documents plus compiled
    tables; they are not global disk files shared across tenants.

## Unmet gates and required continuation

| Area | Remaining work before production cutover |
|---|---|
| Complete role chat parity | Full company registration/initial owner flow and all old structured UI operations through the new agent |
| Domain registry | Offer send/return/review, employment transitions, invitation resend and Google unlink adapters; old routes as thin wrappers only after parity |
| One runtime policy | Retained offer/invitation/employment services still apply legacy checks in addition to compiled V2 authorization |
| Configuration propagation | Legacy employee form/OCR checklist/completeness/status/letters are not all driven by V2 metadata |
| Friendly authoring | Deterministic human permission tables/bullets, reviewed LLM normalization, richer uncertainty fixes, stable arbitrary step rename and mapping UI |
| Config Studio | Editable offer template/signer; all step-mapping choices; full field visibility matrix; real browser acceptance |
| Engine breadth | Custom entities/attachments, as-of queries, delegation, multi-level approvals, SLA escalation and notification templates/inbox |
| Sheets | Existing side-pane/new-window parity, personal-view controls and filtering/sorting UI; current experimental list is paged |
| Bulk operations | Full import previews, row-level errors and rerun idempotency |
| Reliability | Recover running sagas after process death; durable compensation retries; external email deduplication semantics |
| PostgreSQL | Execute additive migrations, query masks/casts and concurrency tests against a real server |
| Remaining pack | Leave balances/accruals/holidays/approvals is not implemented; payroll/statutory code was not added |
| Cleanup targets | No safe Tier B deletion or <1,500-line combined chat target until every shadow golden matches |

Do not enable V2 for general users on this evidence. Use a disposable test database
for review. Keep the old default active while porting the unmatched golden groups.

## Line counts and risks

`verification/line-counts.json` records physical Python lines: legacy chat **4,624**
before and retained after; new agent **449**; engine **3,005**.
Combined chat plus agent is **5,073**; the reduction target is **not met**. No dead
code was declared deleted to improve that number.

Model wording and planning remain nondeterministic. Prompt injection is constrained
by server capabilities but can still distort answers. Tool schemas/catalog context
consume tokens; large reads can exhaust the fixed turn budget. Saga compensation
is selective, not global rollback; external mail is at-least-once. Traces contain
PII and need operational retention/encryption controls. The isolated tests and
partial shadow report do not establish complete production readiness.

## Reproduce

```sh
python -m venv .venv
.venv/bin/pip install -r requirements.lock -r requirements-dev.txt
.venv/bin/python -m pytest tests/test_agent_v2*.py -q --timeout=40
cd frontend
npm ci
npm test
npm run build
```

Run `scripts/shadow_agent_v2.py` with the same Python environment. For browser smoke,
install `requirements-browser.txt`, install Playwright Chromium, and explicitly set
`RUN_AGENT_V2_BROWSER=1`. For private provider evaluation set `GROQ_API_KEY`,
`RUN_AGENT_V2_LIVE=1`, and optionally `AGENT_V2_LIVE_OUTPUT` before running only the
live test. No key belongs in a command argument, committed file or report.
