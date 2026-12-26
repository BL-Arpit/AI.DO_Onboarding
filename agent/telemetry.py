"""Request-local span trees and aggregate SQL metrics. Emit only application-defined fields."""

import json, os, secrets, time, hashlib
from contextvars import ContextVar
from contextlib import contextmanager
from functools import wraps
from datetime import datetime, timezone
from sqlalchemy import event
from log_report import mode, report, emit

_batch = ContextVar("aido_report", default=None)

_current = ContextVar("aido_span", default=None)


def enabled():
    """Check whether telemetry collection is enabled."""
    return os.getenv("TELEMETRY_ENABLED", "true").lower() not in ("0", "false")


def trace_id():
    """Return the active trace identifier when a span exists."""
    return (_current.get() or {}).get("trace_id")


def annotate(**fields):
    """Attach diagnostic fields to the active span."""
    current = _current.get()
    if current is not None:
        current.update(fields)


def review_ref(key):
    """Derive a short correlation reference without logging the review token."""
    return hashlib.sha256(("review:" + key).encode()).hexdigest()[:24]


@contextmanager
def span(name):
    """Record duration, parentage and outcome while restoring the previous span on exit."""
    parent = _current.get()
    if not enabled():
        yield {}
        return
    data = dict(
        event="span",
        name=name,
        trace_id=trace_id() or secrets.token_hex(16),
        span_id=secrets.token_hex(8),
        parent_span_id=parent["span_id"] if parent else None,
        started_at=datetime.now(timezone.utc).isoformat(),
        outcome="ok",
    )
    root = parent is None and name == "http.request" and mode() != "json"
    if root:
        batch_token = _batch.set([])
    context = _current.set(data)
    start = time.perf_counter()
    try:
        yield data
    except BaseException as exc:
        data.update(outcome="error", error_type=type(exc).__name__)
        if isinstance(getattr(exc, "status_code", None), int):
            data["http_status"] = exc.status_code
        raise
    finally:
        _current.reset(context)
        data["duration_ms"] = round((time.perf_counter() - start) * 1000, 3)
        try:
            batch = _batch.get()
            if root:
                report(data, batch, mode())
            elif batch is not None:
                batch.append(data)
            else:
                emit(json.dumps(data, separators=(",", ":")))
        except (OSError, ValueError, TypeError):
            pass
        finally:
            if root:
                _batch.reset(batch_token)


def traced(name):
    """Create a decorator for a named operation span."""
    def decorate(fn):
        """Wrap the target while retaining its signature for FastAPI."""
        @wraps(fn)
        def wrapper(*args, **kwargs):
            """Run the target under the configured trace span."""
            with span(name) as fields:
                result = fn(*args, **kwargs)
                if (
                    name.startswith("graph.")
                    and isinstance(result, dict)
                    and result.get("status") == "failed"
                ):
                    fields["outcome"] = "error"
                return result

        return wrapper

    return decorate


def measure(fn):
    """Wrap workflow execution with per-turn model and tool counters."""
    @wraps(fn)
    def measured(*args, **kwargs):
        """Collect attempt, token and tool statistics for this invocation."""
        stats = dict(status="failed", attempts=0, retries=0, tools=0, cache_hits=0)
        with span("workflow") as fields:
            try:
                result = fn(*args, **kwargs, metrics=stats)
                if result.get("error_code"):
                    fields.update(reason=result["error_code"], outcome="error")
                return result
            finally:
                fields.update(stats, event="workflow")

    return measured


class RequestTrace:
    def __init__(self, app):
        """Keep the downstream ASGI application for traced requests."""
        self.app = app

    async def __call__(self, scope, receive, send):
        """Collect request-local spans and emit a report when the HTTP request ends."""
        if (
            scope["type"] != "http"
            or not enabled()
            or not scope["path"].startswith("/api/")
        ):
            return await self.app(scope, receive, send)
        with span("http.request") as fields:
            fields.update(
                event="request",
                method=(
                    scope["method"] if scope["method"] in ("GET", "POST") else "OTHER"
                ),
                http_status=500,
            )

            async def response(message):
                """Capture HTTP status and propagate the trace header to the client."""
                if message["type"] == "http.response.start":
                    fields.update(http_status=message["status"])
                    if message["status"] >= 400:
                        fields["outcome"] = "error"
                    message["headers"] = list(message.get("headers", [])) + [
                        (b"x-trace-id", fields["trace_id"].encode())
                    ]
                await send(message)

            try:
                await self.app(scope, receive, response)
            finally:
                fields["route"] = getattr(scope.get("route"), "path", "unmatched")


def instrument_sql(engine):
    """Aggregate cursor time on the enclosing span, excluding SQL text and bind parameters."""

    @event.listens_for(engine, "before_cursor_execute")
    def start(conn, cursor, statement, parameters, ctx, many):
        """Record the start time for this SQL execution."""
        if _current.get() is not None:
            ctx._aido_start = time.perf_counter()

    def record(ctx, failed=False):
        """Attribute elapsed database time and failures to the current span."""
        fields = _current.get()
        began = getattr(ctx, "_aido_start", None)
        if fields is None or began is None:
            return
        ctx._aido_start = None
        fields["db_count"] = fields.get("db_count", 0) + 1
        fields["db_ms"] = round(
            fields.get("db_ms", 0) + (time.perf_counter() - began) * 1000, 3
        )
        if failed:
            fields["db_errors"] = fields.get("db_errors", 0) + 1

    @event.listens_for(engine, "after_cursor_execute")
    def finish(conn, cursor, statement, parameters, ctx, many):
        """Record a completed SQL statement without logging its contents."""
        record(ctx)

    @event.listens_for(engine, "handle_error")
    def error(info):
        """Account for a failed SQL execution when a context is available."""
        record(info.execution_context, True)


def file_ref(key):
    """Derive a log-safe correlation reference for a file identifier."""
    return hashlib.sha256(("file:" + str(key)).encode()).hexdigest()[:24]
