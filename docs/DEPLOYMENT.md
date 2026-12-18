# Apply the tracing update

Extract the update ZIP into the Python project root on rbac/workflow and replace matching files. Keep existing environment settings. No new dependency or SQL migration is required.

Run from the repository root with the project virtual environment active.

```powershell
$env:PYTHONPATH = "agent"
python -m pytest -q tests
git status --short
```

Use the existing Render Docker service and root Dockerfile. Set TELEMETRY_ENABLED=true and deploy the reviewed commit to staging. Check /health, then /api/features for X-Trace-ID. Run a synthetic read and cancel a test proposal. Verify trace correlation before production. Set TELEMETRY_ENABLED=false and restart to stop tracing. Roll back by reverting the update commit.
