# AI.DO conservative cleanup report

## Scope and result

Source: `RBAC-groq`, commit `3431b9c037e63b3ff3c6393389cffbb16b7f57f4`.
Working branch: `cleanup/rbac-groq`, in an isolated worktree. The earlier dirty `onboarding-next` worktree was not edited. No remote push or force-push was made. No other branch was checked out or modified.

**All 118 baseline passing tests still pass. Final implementation gate: 190 passed, the same 25 failed.** This is a conservative partial cleanup, not completion of every requested deletion or the chat collapse. Remaining legacy-test ports and behavior-sensitive changes are explicitly deferred below. No existing test or assertion was edited, deleted, weakened, skipped or marked xfail.

The final documentation-only commit is checked again using the same gate; its run is included separately in the evidence archive.

## Baseline and final measurements

Dependencies were installed into `/tmp/aido-cleanup-venv` from both requested requirement files. `pip check` passes. Baseline used the exact requested pytest command plus `-rA` to record every test result. Full output is also retained at `/tmp/baseline.txt`. Committed pytest logs have trailing whitespace normalized; raw captures remain in the evidence archive.

| Measurement | Baseline | Final |
|---|---:|---:|
| Pytest passed | 118 | 190 |
| Pytest failed | 25 | 25 |
| New passing characterization/config tests | 0 | 72 |
| Ruff findings, app + scripts | 70 | 22 |
| Vulture findings, app, >=80% confidence | 1 | 0 |
| Gross deleted runtime/source lines vs baseline | 0 | 3,832 |
| Added runtime/source lines vs baseline | 0 | 164 |
| Runtime/source content size, decimal MB | 8.265 | 6.457 |
| Net runtime/source MB removed | 0 | 1.808 |

Runtime/source metrics cover `app/`, `scripts/`, `config/`, `model/`, `frontend/`, Dockerfile and requirements.txt. They exclude the new test fixtures, documentation and Git history. Line counts are gross diff counts; they do not claim that all additions are deletions. Binary content is reflected in the byte totals.

### Per-file pytest results

| Test file | Baseline pass | Baseline fail | Final pass | Final fail |
|---|---:|---:|---:|---:|
| `tests/test_application.py` | 3 | 5 | 3 | 5 |
| `tests/test_authoritative_workflow.py` | 10 | 0 | 10 | 0 |
| `tests/test_beginner_policy.py` | 19 | 0 | 19 | 0 |
| `tests/test_cleanup_characterization.py` | 0 | 0 | 71 | 0 |
| `tests/test_cleanup_config.py` | 0 | 0 | 1 | 0 |
| `tests/test_company_identity.py` | 6 | 0 | 6 | 0 |
| `tests/test_company_roleplays.py` | 5 | 0 | 5 | 0 |
| `tests/test_context_workflow.py` | 4 | 2 | 4 | 2 |
| `tests/test_contextual_planner.py` | 6 | 0 | 6 | 0 |
| `tests/test_conversation_workspace.py` | 0 | 4 | 0 | 4 |
| `tests/test_conversational_model.py` | 6 | 0 | 6 | 0 |
| `tests/test_customer_workspace.py` | 2 | 1 | 2 | 1 |
| `tests/test_data_reset.py` | 4 | 0 | 4 | 0 |
| `tests/test_employee_search.py` | 0 | 1 | 0 | 1 |
| `tests/test_excel.py` | 1 | 2 | 1 | 2 |
| `tests/test_google_vision_ocr.py` | 1 | 0 | 1 | 0 |
| `tests/test_groq_provider.py` | 12 | 0 | 12 | 0 |
| `tests/test_guided_onboarding.py` | 8 | 0 | 8 | 0 |
| `tests/test_hr_directory.py` | 2 | 0 | 2 | 0 |
| `tests/test_name_matching.py` | 11 | 0 | 11 | 0 |
| `tests/test_onboarding.py` | 0 | 1 | 0 | 1 |
| `tests/test_providers.py` | 4 | 3 | 4 | 3 |
| `tests/test_security_and_ocr.py` | 6 | 5 | 6 | 5 |
| `tests/test_server_setup.py` | 2 | 0 | 2 | 0 |
| `tests/test_smollm_agent.py` | 6 | 0 | 6 | 0 |
| `tests/test_week2.py` | 0 | 1 | 0 | 1 |

## What was applied

1. Added 32 four-extractor golden output cases using synthetic inputs and relevant text constants from existing tests. Added real-auth/SQL/Mongo-mock role and workflow characterization with a stubbed native Groq transport. Added 30 integer parsing/error snapshots and a configuration-checker test. All tests block real HTTP by default.
2. Pinned identity/permission questions for all four roles, invalid native tools, HR invitation draft/confirm/cancel/never-mind/yes-invite behavior, HR employee draft/confirm, super-admin company rename, employee document upload/checklist/submission/HR approval and role denials. Added React/docs asset and session/CSRF checks.
3. Removed inactive HTML/CSS/JS surfaces and exactly 11 unreferenced React bundles; retained `index-B_7BPCBh.js` and `index-D_L9WVxw.css`, as referenced by tracked react/index.html. Added the Docker-built output directory to .gitignore without untracking those referenced assets.
4. Removed the obsolete Docker copy from React index to workspace.html. `/` still serves the built React app. If the build is absent, it returns the explicitly requested plain `frontend not built` 503. Static exposure is restricted to React assets, favicon and Swagger assets. These requested static/fallback changes are explicit exceptions to exact old inactive-URL behavior.
5. Removed the no-op chat-memory module and calls. Preserved the empty `recalled_messages` value consumed downstream. Removed unused `render_reply()` and `_history()` functions. Kept the compatible local-model loaders.
6. Moved root patch instructions to clearly marked historical notes in docs/legacy. Merged root DEPLOYMENT.md into docs/DEPLOYMENT.md, with older instructions explicitly subordinate to current configuration. README is retained. Historical content was preserved rather than silently treated as current advice.
7. Extracted the shared cheque/passbook label scanner. All 32 four-extractor snapshot comparisons remain equal. This verifies parsing of captured OCR text; it does not prove equivalent accuracy for every possible image or a real cloud OCR response.
8. Named the two different confirm/cancel gates without merging their contents. Consolidated three integer parsers through `bounded_int_env()` while keeping caller-specific bounds, exception types, status codes and punctuation in error messages.
9. Added tokenizers and safetensors to requirements.txt using ranges containing the already locked versions. ONNX and llama-cpp remain optional requirement files. Updated scripts/check_config.py to validate live Groq settings locally without sending a cloud request. The script now deliberately directs local-model users to check_local_model.py; application provider behavior is unchanged.
10. Ran Ruff with `--fix` only, never `--unsafe-fixes`. The remaining 21 E402 findings and one E731 lambda assignment were left alone.

## Every original failure

**All 25 original failures are still failing, unchanged.** Their category, observed cause and replacement-intent coverage/gaps are listed individually in [BASELINE.md](BASELINE.md). The raw failure reports are [baseline-pytest.txt](baseline-pytest.txt) and [final-pytest.txt](final-pytest.txt).

Category A ports are not complete for every old assertion. In particular, the old pre-employee upload flow, import-preview confirmation/expiry protocol, exact chunked-body limit case and blank-field review expectations have not been proven equivalent on live routes. Their tests and dependent legacy modules remain. Existing coverage of a related flow is not presented as an exact port. No old test was deleted.

## OpenAPI and UI contract

`app.openapi()` before and after is identical after sorted JSON serialization. [openapi.diff](openapi.diff) is empty; unmounted routers never contributed paths. Both snapshots are retained in this directory.

| UI surface | Evidence | Limit |
|---|---|---|
| /api/auth/login, logout, password, session | Existing auth tests, four-role setup/activation and new live CSRF/logout checks | TestClient and SQLite, not a live browser/Postgres deployment |
| /api/conversations and turn operations | Native Groq characterization plus existing role/workspace tests | Some legacy conversation tests still fail for documented obsolete assumptions |
| Employee document upload and authenticated preview | New upload/review scenario and existing roleplays; authorized preview returns 200 | OCR service is stubbed in workflow tests |
| /api/organizations/current, setup and setup-state flows | Company setup/rename tests and existing roleplays | No real invitation email is sent |
| React JS/CSS/favicon and /docs resources | Every asset URL referenced by the served React index and docs HTML returns 200 | Not a visual browser test |
| /api/onboarding/export, all conversation pagination/attachment permutations | Paths remain identical in OpenAPI; handlers unchanged except safe import cleanup | Not every endpoint/permutation was individually exercised by a new 200-response test; this cannot be certified exhaustively |

The complete React build succeeds with `npm ci` and `npm run build` in an isolated temporary copy. frontend/src/main.jsx is unchanged. That build emits `index-DxAGGuAx.js`; the tracked prebuilt index still references `index-B_7BPCBh.js`. This pre-existing source/build-artifact distinction was not repaired by changing frontend behavior. Docker continues to generate its own build.

## Protected behavior and known issues intentionally preserved

- `app/core/auth.py`: byte-for-byte unchanged.
- `app/security/policy.py`: byte-for-byte unchanged.
- `frontend/src/main.jsx`: byte-for-byte unchanged.
- Groq `request()`, `text()` and `decide()` have identical ASTs to the baseline. System-prompt text, tool validation, timeout/rate-limit handling and returned messages are unchanged. Integer-helper outcomes have separate exact snapshots.
- `yes invite` with no pending action is excluded at the primary planner gate but can reach the secondary planner for owner/HR/employee; super-admin takes its setup path. The new four-role gate characterization pins this asymmetry. It remains an owner decision, not a silent cleanup fix.
- `supported_government`, `supported_bank` and `supported_stages` are decorated Pydantic validators, not dead methods. They remain.
- bootstrap_test_hr() is **not gated to non-production** at main.py startup. When no reset is active, it is called regardless of APP_ENV and acts if TEST_HR credentials are configured. It remains unchanged.
- Env-triggered AIDO_RESET_* behavior and startup bootstrap order are unchanged.
- Existing owner-vs-HR permissions and employee correction-request requirements remain, even where older tests assume broader authority.
- Existing schema/table layouts, optimistic versions, soft deletion and auditing remain.
- The login throttle, session timing, Argon2id and scrypt fallback remain.

## Proposed, not applied

| Change | Why deferred / risk | Recommended approach |
|---|---|---|
| Cache one Settings.load instance | Tests read changed env between calls, including PostgreSQL alias precedence. Blind caching changes observable behavior; cache invalidation only at fixture setup is insufficient. | Specify when runtime env changes must take effect, then add cache-clear/invalidation tests before introducing a lifecycle-bound cache. |
| Remove double Settings.load in authenticate | Coupled to the same repeated-env-read semantics; not proven fully neutral in all supported configurations. | Resolve the settings lifecycle contract first, then remove duplicate reads under pinned auth tests. |
| Make current_user synchronous | It sets tenant_context in the request task. A naive sync dependency sets it in a worker context and may lose tenant scope downstream. | Offload only blocking work; keep tenant_context assignment in the async request context. Verify concurrent multi-tenant SQLite and Postgres behavior before applying. |
| Delete legacy routers/providers/configs/env keys | Retained failing tests and passing direct-module tests still depend on this stack. Remaining Category A intents are not all ported. | Complete and review ports before deleting dependent modules/tests. Keep current 404 contracts for unmounted routes. |
| Delete unused public Pydantic response classes | Not needed for this bounded cleanup; broader public import/schema compatibility has not been characterized. | Audit consumer imports and serialization contracts, then delete only genuinely unreferenced classes in an isolated commit. |
| Collapse chat dispatch / move all API-reached logic into services | Alternate provider and legacy control paths remain reachable. Reorganizing handlers also affects current monkeypatch seams and import cycles. | First characterize unset CHAT_PROVIDER and local-GGUF scenarios, then move one domain handler at a time with API compatibility wrappers. |
| Remove CNN/NPZ/GGUF support or rename shared model module | Docker selects Groq, but provider_settings supports unset/local settings and passing tests exercise those paths. The requested stop condition applies. | Obtain a separate decision to retire these supported configurations, or preserve them during a later mechanical module move. |
| Remove Mongo/Qdrant/SQLite/Postgres | Explicitly out of scope; changes persistence and isolation guarantees. | Separate migration design, backups, parity tests and rollback plan. |
| Change throttle/session/CSRF/role policy/scrypt fallback | Security and authentication behavior would change. | Separate reviewed security change with compatibility/abuse tests. |
| Move AIDO_RESET_* to CLI or remove/gate test HR bootstrap | Alters startup provisioning and reset compatibility. Test HR currently also works in production when configured. | Document an explicit deprecation/migration plan; require separate authorization for startup behavior changes. |
| Rewrite Groq prompt or switch OCR providers | Direct conversational/extraction behavior change. | Evaluate separately with golden transcripts and four-document image fixtures. |
| Split React component or redesign UI | Explicitly out of scope. | Separate UI-only work with interaction and visual checks. |
| Change statuses, schemas, errors or confirmation flow | Violates the preservation rule except the requested missing-build/static-surface cleanup. | Treat as product changes with explicit approved expectations, never lint/dead-code fixes. |

Phase 3 was not performed. The application still has chat-to-API imports and alternate dispatch paths. This report does not represent them as eliminated.

## Verification and limits

- Every implementation commit was followed by the complete pytest suite and exact comparison of the original 118 pass nodes; no regression or new failure occurred.
- Phase gates also ran Ruff, Vulture and OpenAPI comparison; importing app.main succeeds.
- No unsafe Ruff fixes were applied. The full suite is intentionally not all green because the original 25 failures remain.
- Docker is not installed; `docker build .` and container startup were not verified. The frontend stage's npm build succeeded and Python dependencies install successfully, but that is not an image-build certificate.
- No real Groq, Gmail, Vision, Mongo, Qdrant or PostgreSQL service was used to prove integration behavior. Groq uses MockTransport, conversation tests use mongomock and business tests use temporary SQLite. Real cloud and concurrency parity remains unverified.
- No live Render deployment or visual browser roleplay was performed. Every UI-called endpoint was not exhaustively exercised under every role/configuration; the OpenAPI contract is unchanged and the documented representative scenarios pass.
- Static reference checks cannot prove the absence of unknown out-of-repository consumers. The cleanup only claims the repository scope supplied in the task.

## Files and reproduction

Use Python 3.12 and the installed lock/dev dependencies. Full gates are reproducible with:

```bash
python -m pip install -r requirements.lock -r requirements-dev.txt vulture
python -m pytest -q -p no:cacheprovider -rA
ruff check app scripts --statistics
vulture app --min-confidence 80
python -c 'import app.main'
```

Expect 25 existing pytest failures; compare node IDs against BASELINE.md and the raw baseline. Do not treat an exit code of 1 as a passing suite without that comparison.

The delivery Git bundle contains only the cleanup branch's commits since 3431b9c. Fetch it into a repository that already has that base commit, review the branch, then merge through your normal review process. A binary-capable patch is also provided. No automatic deployment or push was performed.
