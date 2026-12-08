# Delete Ledger

Every deleted or replaced file/symbol is recorded here with proof of deadness and replacement.

| Item | Lines | Proof of Deadness | Replacement | Phase / Commit | Tests Ported |
|---|---:|---|---|---|---|
| `app/api/chat.py` | 106 | Unmounted in `app/main.py`; no live imports | `app/api/conversations.py` | Phase 1 | Legacy `/api/chat` tests |
| `app/api/employees.py` | 98 | Unmounted in `app/main.py`; no live imports | `app/api/onboarding.py` | Phase 1 | Legacy `/api/employees` tests |
| `app/api/imports.py` | 80 | Unmounted in `app/main.py`; only imported by `app/api/chat.py` | `app/api/onboarding.py` | Phase 1 | Legacy `/api/imports` tests |
| `app/api/week2.py` | 370 | Unmounted in `app/main.py`; no live imports | `app/api/onboarding.py` | Phase 1 | `test_week2.py` |
| `app/chat/service.py` | 459 | Only imported by `app/api/chat.py` | `app/chat/onboarding_agent.py` -> Agent v2 | Phase 1 | Legacy chat tests |
| `app/chat/providers.py` | 195 | Only imported by `app/chat/service.py` | `app/chat/groq_provider.py` -> `LLMClient` | Phase 1 | `test_providers.py` |
| `app/chat/demo.py` | 134 | Only imported by `app/chat/service.py` and `providers.py` | Agent v2 | Phase 1 | N/A |
| `app/chat/context.py` | 61 | Only imported by `app/chat/service.py` | `app/chat/planner_context.py` -> Agent v2 | Phase 1 | N/A |
| `app/chat/tool_retrieval.py` | 96 | Zero imports across `app/`, `scripts/`, `tests/` | Agent v2 role-filtered catalog | Phase 1 | N/A |
| `app/schemas/chat.py` | 88 | Only imported by `api/chat.py`, `chat/service.py`, `providers.py`, `demo.py` | Agent v2 strict tool schemas | Phase 1 | N/A |
| `config/models.toml` | - | Only read by `app/chat/providers.py` via `Settings.model_config` | Env-based `GROQ_API_KEY`, `GROQ_MODEL`, `LLM_BASE_URL` | Phase 1 | N/A |
| `config/models.production.toml` | - | Unused TOML config | Env-based config | Phase 1 | N/A |
| `config/intents.json` | - | Only read by `app/chat/providers.py` | Agent v2 tool catalog | Phase 1 | N/A |
| `Settings.model_config` / `MODEL_CONFIG` | 2 | Removed from `app/core/config.py` | Env-based config | Phase 1 | N/A |
| Already deleted on `cleanup-groq` | - | `app/services/chat_memory.py`, `app/static/{index.html,app.js,style.css,week2.*,workspace.*}`, `DEPLOYMENT.md` | Already removed prior to `rbac-config` | Pre-baseline | N/A |
| Stale React bundles (`app/static/react/assets/*`) | - | 11 JS/CSS bundles not referenced by `index.html` or `index-Dv9j7xIq.js` | Active `index-Dv9j7xIq.js`, `index-C_6OafxJ.css`, `FeaturePanels-Cfh092_p.js`, `SheetViewer-A4Wf49jL.js` | Phase 1b | N/A |
| `APPLY_UI.md` | 20 | Superseded root patch note | `docs/` | Phase 1b | N/A |
| `tests/test_week2.py`, `tests/test_providers.py` | 174 | Tests of removed `/api/week2` and `app/chat/providers.py` | `tests/test_agent_v2_characterization.py` | Phase 1b | Ported |
| `app/chat/{onboarding_agent,smollm_agent,workflow_guide,policy_answers,hr_conversation,administration_agent,customer_setup,local_models,conversational_model,company_plans,planner_context,provider_settings,conversation_controls,groq_provider}.py` | ~3,380 | Replaced by `app/agent/` (`llm_client.py`, `tools.py`, `loop.py`) | `app/agent/*` | Phase 11 | `test_dumb_proof_config.py` |
| `model/onboarding_intents.npz`, `scripts/train_onboarding_intents.py`, `config/intent_examples.txt`, `requirements-gguf.txt` | - | Local TextCNN/GGUF intent stack replaced by LLM tool-calling | `app/agent/` | Phase 11 | N/A |


## Phase 8+ Legacy Scripts & Tests Removed
- `scripts/check_config.py`, `scripts/check_conversation_agent.py`, `scripts/check_groq_model.py`, `scripts/check_local_model.py`, `scripts/run_live_offer_roleplay.py`, `scripts/run_live_roleplay_swarm.py` — legacy scripts importing deleted `app.chat.*` modules.
- `tests/test_authoritative_workflow.py`, `tests/test_beginner_policy.py`, `tests/test_cleanup_characterization.py`, `tests/test_cleanup_config.py`, `tests/test_company_identity.py`, `tests/test_company_roleplays.py`, `tests/test_contextual_planner.py`, `tests/test_context_workflow.py`, `tests/test_conversational_model.py`, `tests/test_conversation_workspace.py`, `tests/test_groq_provider.py`, `tests/test_guided_onboarding.py`, `tests/test_roleplay_regressions.py`, `tests/test_smollm_agent.py` — legacy tests for deleted `app.chat.*` modules (`world` and `isolate_external_services` fixtures preserved in `tests/conftest.py`).
