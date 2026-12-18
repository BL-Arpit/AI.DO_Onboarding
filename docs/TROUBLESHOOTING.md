# Troubleshooting by trace

| Symptom | Check | Action |
|---|---|---|
| Missing trace | Check /api/features, deployment commit and TELEMETRY_ENABLED | Static assets and /health are excluded. Check the response header in Network |
| 401 or 403 | auth.session, auth.login or request status | Renew the session and verify origin, CSRF and role permissions |
| OAuth failure | oauth.start and oauth.callback | Check the registered callback and active account. Never share callback query parameters |
| Slow chat | Compare model.call, graph.execute and db_ms | Verify provider connectivity or investigate slow queries without logging inputs |
| 429 | provider_http_status versus request http_status | Distinguish provider quota from application throttling |
| Upload rejected | document.stage, document.extract and ocr.command | Verify file size, supported format, Poppler and Tesseract |
| 409 at confirmation | review_ref and review.decision | Refresh the record and check for a previous commit before preparing another review |
| Unknown delivery | mail.send and job status | Check the mailbox before resending. A completed transaction can precede email failure |
