# Migration Map

Maps old modules to new modules or data rows.

| Old Module | New Module / Data Row | Notes |
|---|---|---|
| `app/chat/groq_provider.py` | `app/agent/llm_client.py` | Env-configured (`GROQ_API_KEY`, `GROQ_MODEL`, `LLM_BASE_URL`), strict JSON schema validation + 1 retry |
| `app/chat/smollm_agent.py` + `onboarding_agent.py` | `app/agent/loop.py` + `app/agent/tools.py` | Bounded tool loop behind `FEATURE_AGENT_V2` |
| `app/security/policy.py` | `app/security/policy.py` (`authorize()`) + `policy_rules` table | Compiled from `rules.md` + `platform_guardrails.yaml` |
| `app/services/company_config.py` + `tenant_metadata.py` | `app/config_md/` (`company_md.py`, `rules_md.py`, `compiler.py`) + `meta_*` catalog | Two plain MD files compiled into catalog tables |
| `app/services/feature_actions.py` + per-feature preview/confirm | `app/services/pending_actions.py` + `POST /api/actions/{token}/confirm` | Unified proposal & confirmation pipeline |
| `app/services/employee_search.py` + `name_matching.py` | `find_entities` tool | Ranked candidates, never guessed |
