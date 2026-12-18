# Verification

The local Vite production build passed. The retained frontend suite passed 15 tests. Python passed 15 tests. The platform passed 45 tests, including the HTTP integration test using a simulated model and real Python workflow. Two PostgreSQL tests were skipped locally. The retired alternative interface and its tests are outside this distribution.

The included GitHub workflow provisions disposable PostgreSQL databases and uses synthetic data. Never point test variables at production. Hosted CI, the full Docker image, the live Render service, real Google sign-in, model inference and production databases have not been verified in this revision.

Use the root Dockerfile on Render. Retain the existing environment and verify the temporary Ollama URL before sending any data. After deployment check /health, authenticate with a test account, submit a synthetic document, refresh a pending review and cancel it. Verify the cancellation survives a reload. Check Render logs for workflow and request events.
