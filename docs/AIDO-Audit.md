# AIDO source audit and cleanup

## Scope

The source was reconstructed from AI.DO-Python-Render.zip and 28 subsequent update archives, in chronological order through AIDO-HR-Directory.zip. Later paths supersede earlier copies. The installer’s update/ prefix was removed. This is a reviewable snapshot. Compare it with your branch before deployment because changes outside those archives could be absent. No production database, credentials, or deployment was used.

## Removal decisions

| Path | Evidence and action |
|---|---|
| frontend/src/results.jsx | The live entry point uses vision-results.jsx. Removed the old card renderer. |
| frontend/src/employee.jsx and settings.jsx | Only the obsolete results renderer imported them. Removed both. |
| frontend/src/vision-transport.js | No active imports. The current client uses api.js. Removed. |
| config/agent.md | Merged into the workspace section of config/PROMPTS.md and removed the old file. |
| agent/requirements.txt | Combined two jsonschema requirements into one versioned entry with format support. |
| render.env and old installers | Excluded from the bundle. Preserve deployment settings outside the source tree. |

The four obsolete frontend paths also appear in the original refactor installer’s removal list. These were superseded implementations. The remaining project had no byte-identical files, and a Python AST comparison found no identical function bodies in the original backend. A scan across Python and frontend source found no shared blocks of ten consecutive stripped nonblank lines over 200 characters in different files. These checks cannot rule out equivalent logic written differently.

## Prompt editing

Edit config/PROMPTS.md in the source tree and restart the service. Keep section keys and blank lines between sections intact. The separate download is a copy for review. All 21 entries were compared with the original instructions. The loader reconstructs 13 static tool descriptions and the dynamic company query uses a separate section. It builds fresh tool data for each turn to prevent permissions or operation IDs leaking across requests. Tool parameter schemas remain in tools.json. The default company instruction is resolved by database.config. Existing tenant overrides remain in the database. The first-run form, UI labels and user messages remain separate from model prompts.

## Other changes

- The legacy invitation path now compares a corrected address with the current user's normalized email. Previously it referenced an undefined variable.
- Restored the earlier mail provider error helper and added its allowlisted code to failure metadata. The Gmail test explicitly selects the mocked API transport.
- The schema endpoint retrieves optional settings with the same tenant's completed setup marker. This saves one round trip and retains the original fallback for missing settings. The preload dictionary is local to that request.
- Tests now account for HR profiles created at startup, target the actual onboarding record, and check that direct directory reads avoid inference. The three-query test limit remains unchanged.

## Components retained

Keep migrate.py, migrations/env.py and both revision scripts together. Docker runs the migration entry point before serving existing workspaces. Alembic records revisions in aido_py_version. seed_policy.py is an administrative command for tenants lacking rules. reset_db.py is still called before migration and guarded by environment flags. Review reset settings before deployment. The cleanup leaves this operational behavior intact.

SheetPanel and DocumentPanel handle distinct previews. The direct chat directory route bypasses inference. The tool route remains available for model-selected requests and reopening a panel. Repeated names such as actor, catalog, complete and preview have different contracts.

## Verification and remaining risks

The reconstructed baseline had 28 passing and six failing backend tests. The final suite passed 38 tests including four new prompt cases. Coverage reached 75.81% against the 74% CI requirement. Ruff F checks, the production frontend build, 16 frontend tests and the development SQLite health check passed. Five warnings involved the test framework and SQLite index reflection. No Docker runtime, live PostgreSQL migration, real mail, Google sign-in or provider call was verified. Schema drafting and tool dispatch have limited test coverage at 18% and 34% respectively. Prioritize those integration tests before further consolidation.

Use a clean directory. Overlaying a ZIP will leave obsolete files behind. Follow README.md for local checks.
