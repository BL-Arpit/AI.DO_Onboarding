# Trace a request on Render

The default LOG_FORMAT=pretty prints a grouped report for each completed API request. LOG_FORMAT=compact prints one line per request. LOG_FORMAT=json preserves individual JSON spans for log analytics. LOG_LEVEL=INFO shows all reports. WARNING hides successful reports, and ERROR shows request or workflow failures only. Level filtering applies to pretty and compact. TELEMETRY_ENABLED=false disables all three.

Pretty timestamps use IST. Execution rows include child time, so do not sum them. Database totals sum directly attributed SQL counters across all spans. A warning indicates a child error even if the overall workflow completed. Render may display each line separately. Use compact for busy services.

## Find a request in JSON mode

1. In browser Developer Tools open Network. Select an API call and copy the X-Trace-ID response header.
2. Search the Render logs for that ID. Find event=request and follow parent_span_id to span_id. Children finish first. Durations include nested work, so do not add them together.
3. For a review, search review_ref to find both preview and decision. The decision also contains origin_trace when the preview was traced. For uploads, file_ref links staging to subsequent reads.
4. Check event=workflow even on HTTP 200. A model failure may be returned as a conversational response.

| Field | Meaning |
|---|---|
| trace_id, span_id, parent_span_id | Server-generated request and nested operation identifiers |
| started_at, duration_ms | UTC start and monotonic elapsed time |
| outcome, error_type | Span result and exception class, without exception messages |
| route, http_status | Endpoint template and HTTP result |
| db_count, db_ms, db_errors | SQL cursor calls, elapsed time and failures directly attributed to the span. Missing counters mean no recorded queries |
| provider, attempts, retries, tokens | Model counters per workflow. Tokens may be estimated when provider usage is absent |
| tools, cache_hits, steps | Tool requests, reused reads and inference steps |
| operation, command, tool | Controlled identifiers from the application catalog |
| decision, delivery | Confirmation or cancellation and SMTP outcome |

Logs go to stdout. No external collector or extra inference calls are required. The request timer includes background work that finishes after the response is sent. A successful preview does not establish a commit. Verify the review transaction separately. SMTP acceptance does not confirm inbox delivery.

These custom events omit prompts, answers, document text, filenames, SQL, bind values, credentials and raw record identifiers. Restrict access to logs. Other infrastructure logs have separate controls. TELEMETRY_ENABLED=false disables these events and the trace header. This is application-level JSON tracing, without OTLP export or automatic cross-service propagation.
