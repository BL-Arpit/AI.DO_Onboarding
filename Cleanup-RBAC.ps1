# Preview by default. Back up before removing only explicitly listed, unchanged Git files.
[CmdletBinding()]
param([switch]$Apply,[switch]$IncludeLegacyPython)
$ErrorActionPreference='Stop'
$root=(Get-Location).ProviderPath
$top=git rev-parse --show-toplevel
if ($LASTEXITCODE -ne 0 -or !$top -or ([IO.Path]::GetFullPath($top) -ne $root)) {throw 'Run from the Git repository root.'}
foreach ($marker in 'frontend/src/main.jsx','platform/src/server.js','agent/pipeline.py') {
 if (!(Test-Path -LiteralPath $marker -PathType Leaf)) {throw "Wrong project or missing $marker"}
}
$branch=git branch --show-current
if ($LASTEXITCODE -ne 0 -or !$branch) {throw 'Check out a named Git branch first.'}
if ($Apply -and $branch -cne 'rbac/workflow') {throw 'Apply requires rbac/workflow.'}
$targets=@(
  'frontend/src/AgentWorkspace.jsx',
  'frontend/src/AgentWorkspace.test.jsx',
  'frontend/src/CatalogWorkspace.jsx',
  'frontend/src/CatalogWorkspace.test.jsx',
  'frontend/src/ConfigStudio.jsx',
  'frontend/src/ConfigStudio.test.jsx',
  'frontend/src/agent-workspace.css',
  'frontend/src/config-studio.css',
  'frontend/src/features.css',
  'frontend/src/icons.jsx',
  'frontend/src/main.test.jsx',
  'frontend/src/modern.css'
)
if ($IncludeLegacyPython) {
 $targets+=@(
  'app/__init__.py',
  'app/agent/__init__.py',
  'app/agent/client.py',
  'app/agent/context.py',
  'app/agent/loop.py',
  'app/agent/settings.py',
  'app/agent/tools.py',
  'app/agent/trace.py',
  'app/api/__init__.py',
  'app/api/agent_records.py',
  'app/api/agent_v2.py',
  'app/api/auth.py',
  'app/api/conversations.py',
  'app/api/google_login.py',
  'app/core/__init__.py',
  'app/core/auth.py',
  'app/core/config.py',
  'app/core/context.py',
  'app/core/deployment.py',
  'app/core/env.py',
  'app/core/features.py',
  'app/core/middleware.py',
  'app/engine/__init__.py',
  'app/engine/accounts.py',
  'app/engine/actions.py',
  'app/engine/catalog.py',
  'app/engine/configuration.py',
  'app/engine/delivery.py',
  'app/engine/documents.py',
  'app/engine/domain.py',
  'app/engine/jobs.py',
  'app/engine/modules.py',
  'app/engine/policy.py',
  'app/engine/query.py',
  'app/engine/readers.py',
  'app/engine/records.py',
  'app/engine/setup.py',
  'app/engine/storage.py',
  'app/engine/views.py',
  'app/engine/workflows.py',
  'app/extraction/__init__.py',
  'app/extraction/classifier.py',
  'app/extraction/documents/__init__.py',
  'app/extraction/documents/extractors/__init__.py',
  'app/extraction/documents/extractors/aadhaar.py',
  'app/extraction/documents/extractors/cheque.py',
  'app/extraction/documents/extractors/labels.py',
  'app/extraction/documents/extractors/pan.py',
  'app/extraction/documents/extractors/passbook.py',
  'app/extraction/documents/models/__init__.py',
  'app/extraction/documents/models/documents.py',
  'app/extraction/documents/validators/__init__.py',
  'app/extraction/documents/validators/aadhaar.py',
  'app/extraction/documents/validators/cheque.py',
  'app/extraction/documents/validators/pan.py',
  'app/extraction/documents/validators/passbook.py',
  'app/extraction/ocr/__init__.py',
  'app/extraction/ocr/base.py',
  'app/extraction/ocr/google_vision.py',
  'app/extraction/ocr/preprocessing.py',
  'app/extraction/ocr/tesseract.py',
  'app/extraction/pipeline.py',
  'app/extraction/service.py',
  'app/extraction/settings.py',
  'app/fixtures/__init__.py',
  'app/main.py',
  'app/repositories/__init__.py',
  'app/repositories/conversations.py',
  'app/repositories/database.py',
  'app/repositories/feature_schema.py',
  'app/schemas/__init__.py',
  'app/schemas/agent.py',
  'app/schemas/chat.py',
  'app/schemas/employee.py',
  'app/schemas/responses.py',
  'app/security/__init__.py',
  'app/security/policy.py',
  'app/services/__init__.py',
  'app/services/agent_entry.py',
  'app/services/context_index.py',
  'app/services/data_reset.py',
  'app/services/document_preview.py',
  'app/services/embeddings.py',
  'app/services/employee_search.py',
  'app/services/employees.py',
  'app/services/employment.py',
  'app/services/excel.py',
  'app/services/google_login.py',
  'app/services/identity.py',
  'app/services/invitations.py',
  'app/services/mail.py',
  'app/services/master_workbook.py',
  'app/services/name_matching.py',
  'app/services/offer_letters.py',
  'app/services/offer_templates.py',
  'app/services/onboarding.py',
  'app/services/tenant_metadata.py',
  'app/static/__init__.py',
  'run.py',
  'tests/__init__.py',
  'tests/conftest.py',
  'tests/pure_v2_helpers.py',
  'tests/test_agent_v2_engine.py',
  'tests/test_agent_v2_loop.py',
  'tests/test_agent_v2_properties.py',
  'tests/test_agent_v2_storage_migration.py',
  'tests/test_agentic_restoration.py',
  'tests/test_excel.py',
  'tests/test_google_vision_ocr.py',
  'tests/test_name_matching.py',
  'tests/test_pure_v2_domain.py',
  'tests/test_pure_v2_flow.py',
  'tests/test_pure_v2_records.py',
  'tests/test_server_setup.py'
 )
}
# Snapshot overlapping files before the user extracts the replacement ZIP.
$shared=@(
  '.dockerignore',
  '.env.example',
  '.gitignore',
  'Dockerfile',
  'README.md',
  'agent.Dockerfile',
  'agent/pipeline.py',
  'agent/requirements.lock',
  'agent/requirements.txt',
  'agent/test_pipeline.py',
  'agent/test_provider.py',
  'compose.yaml',
  'config/agent.md',
  'config/blueprint.json',
  'config/company.json',
  'config/legacy-bindings.json',
  'config/runtime.json',
  'docs/ARCHITECTURE.md',
  'docs/FEATURE_EXECUTION.md',
  'docs/FILE_MANIFEST.json',
  'docs/OLLAMA.md',
  'docs/UI_SOURCE.md',
  'docs/VALIDATION.md',
  'frontend/index.html',
  'frontend/package-lock.json',
  'frontend/package.json',
  'frontend/public/assets/favicon.svg',
  'frontend/src/AuthScreen.jsx',
  'frontend/src/main.jsx',
  'frontend/src/message-text.js',
  'frontend/src/message-text.test.js',
  'frontend/src/style.css',
  'frontend/src/vision-results.jsx',
  'frontend/src/vision-results.test.jsx',
  'frontend/src/vision-transport.js',
  'frontend/src/vision.test.jsx',
  'frontend/vite.config.js',
  'platform.Dockerfile',
  'platform/package-lock.json',
  'platform/package.json',
  'platform/src/auth.js',
  'platform/src/connectors.js',
  'platform/src/conversation-history.js',
  'platform/src/engine.js',
  'platform/src/expressions.js',
  'platform/src/legacy-policy.js',
  'platform/src/legacy-store.js',
  'platform/src/legacy-ui.js',
  'platform/src/memory.js',
  'platform/src/model-providers.js',
  'platform/src/server.js',
  'platform/src/store.js',
  'platform/src/tools.js',
  'platform/test/bridge.test.js',
  'platform/test/engine.test.js',
  'platform/test/existing.test.js',
  'platform/test/fixtures/antigravity-schema.json',
  'platform/test/fixtures/existing-policy.json',
  'platform/test/fixtures/existing-postgres.sql',
  'platform/test/fixtures/existing-sqlite.sql',
  'platform/test/history.test.js',
  'platform/test/legacy-ui.test.js',
  'platform/test/model-providers.test.js',
  'render.env',
  'render.yaml',
  'scripts/check-existing-db.mjs',
  'scripts/import-conversations.mjs',
  'scripts/init-env.mjs',
  'scripts/start.mjs',
  'scripts/use-qwen.mjs'
)
function Test-RegularProjectFile([string]$relative) {
 $current=$root
 foreach ($piece in $relative.Split('/')) {
  $current=Join-Path $current $piece
  if (!(Test-Path -LiteralPath $current)) {return $false}
  $item=Get-Item -LiteralPath $current -Force
  if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {throw "Link or junction refused: $current"}
 }
 return !$item.PSIsContainer
}
$tracked=@(git ls-files --cached)
if ($LASTEXITCODE -ne 0) {throw 'Could not list tracked files.'}
$changed=@(git diff --no-renames --name-only HEAD --)
if ($LASTEXITCODE -ne 0) {throw 'Could not check local changes.'}
$remove=@()
foreach ($file in $targets) {
 if (!(Test-RegularProjectFile $file)) {continue}
 if ($file -cnotin $tracked -or $file -in $changed) {Write-Warning "Keeping untracked or changed file: $file";continue}
 $remove+=$file
 Write-Host "REMOVE after backup: $file"
}
$overlap=@($shared | Where-Object { Test-RegularProjectFile $_ })
Write-Host "Branch $branch | Remove $($remove.Count) | Back up $($overlap.Count) overlapping files"
if (!$Apply) {Write-Host 'Preview only. No changes made.';return}
if (!$remove.Count) {Write-Host 'No eligible files to remove. No backup created.';return}
$parent=Split-Path -Parent $root
$backup=Join-Path $parent ('AIDO-backup-'+[guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($backup)
Write-Host "Private backup: $backup"
$hashes=@{}
foreach ($file in ($remove+$overlap)) {
 $src=Join-Path $root $file
 $dst=Join-Path $backup $file
 [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($dst))
 [IO.File]::Copy($src,$dst,$false)
 $hashes[$file]=(Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash
 if ((Get-FileHash -LiteralPath $src -Algorithm SHA256).Hash -ne $hashes[$file]) {throw "Backup mismatch: $file"}
}
$remove | Set-Content -LiteralPath (Join-Path $backup 'cleanup-list.txt') -Encoding UTF8
foreach ($file in $remove) {
 if (!(Test-RegularProjectFile $file) -or (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $hashes[$file]) {throw "File changed during cleanup: $file"}
 [IO.File]::Delete((Join-Path $root $file))
}
Write-Host 'Cleanup complete. No Git changes staged. Review git status before committing.'
