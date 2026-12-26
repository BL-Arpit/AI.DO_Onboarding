"""Render one request-local execution report without logging payloads or SQL."""

import os
from datetime import datetime, timedelta, timezone
from threading import Lock

_output = Lock()
_ist = timezone(timedelta(hours=5, minutes=30))
_names = {
    "chat.turn": "Chat turn",
    "graph.infer": "Model inference",
    "graph.execute": "Tool execution",
    "graph.review": "Human review",
    "workflow": "LangGraph workflow",
    "model.call": "Model API",
}
_links = (
    "review_ref",
    "origin_trace",
    "file_ref",
    "reason",
    "error_type",
    "delivery",
    "decision",
    "provider_http_status",
    "provider_hint",
)


def mode():
    """Select a supported trace output format from the environment."""
    value = os.getenv("LOG_FORMAT", "pretty").strip().lower()
    return value if value in ("pretty", "json", "compact") else "pretty"


def emit(text):
    """Write a complete report under a lock to avoid interleaved log lines."""
    with _output:
        print(text, flush=True)


def report(root, children, style):
    """Format the collected spans and counters for a single request."""
    events = [root, *children]
    workflow = next((e for e in children if e["name"] == "workflow"), None)
    errors = any(e["outcome"] == "error" for e in events)
    status = (
        "ERROR"
        if root["outcome"] == "error" or (workflow and workflow["outcome"] == "error")
        else "WARNING" if errors else "SUCCESS"
    )
    level = os.getenv("LOG_LEVEL", "INFO").upper()
    if (
        level == "ERROR"
        and status != "ERROR"
        or level == "WARNING"
        and status == "SUCCESS"
    ):
        return

    def total(field):
        """Sum one metric across the request's events."""
        return sum(e.get(field, 0) for e in events)

    route = f"{root.get('method','')} {root.get('route','unmatched')}"
    timestamp = (
        datetime.fromisoformat(root["started_at"])
        .astimezone(_ist)
        .strftime("%Y-%m-%d %H:%M:%S IST")
    )
    db = total("db_count")
    ms = total("db_ms")
    code = root.get("http_status", 500)
    latency = root["duration_ms"]
    if style == "compact":
        line = f"AI.DO | {timestamp} | {status} | {route} | HTTP {code} | {latency:.2f} ms | DB {db} ({ms:.2f} ms) | {root['trace_id']}"
        if workflow:
            line += f" | {workflow.get('provider','unknown')} | tokens={workflow.get('tokens','unknown')} retries={workflow.get('retries',0)} tools={workflow.get('tools',0)}"
        for key in _links:
            values = dict.fromkeys(str(e[key]) for e in events if e.get(key))
            if values:
                line += " | " + key + "=" + ",".join(values)
        emit(line)
        return
    bar = "=" * 62
    lines = [
        bar,
        " AI.DO | " + ("WORKFLOW EXECUTION" if workflow else "API REQUEST"),
        bar,
    ]

    def field(k, v):
        """Append a labeled value using the report's column alignment."""
        lines.append(f" {k:<16} : {v}")

    def section(title):
        """Start a new section in the human-readable report."""
        lines.extend(["-" * 62, " " + title, "-" * 62])

    field("Timestamp", timestamp)
    field("Trace ID", root["trace_id"])
    field("Endpoint", route)
    field("Status", status)
    if children:
        section("EXECUTION BREAKDOWN")
        tree = {}
        for e in sorted(children, key=lambda x: x["started_at"]):
            tree.setdefault(e["parent_span_id"], []).append(e)

        def walk(parent, depth):
            """Traverse child spans in execution order and indent them by depth."""
            for e in tree.get(parent, []):
                name = e["name"]
                label = _names.get(name, name.replace(".", " ").title())
                if name == "model.call" and workflow:
                    label = str(e.get("provider") or workflow.get("provider", "model")).title() + " API"
                extra = e.get("operation") or e.get("command") or e.get("tool")
                if extra:
                    label += " / " + extra
                label = "  " * depth + label
                lines.append(
                    f" {label:<36} {e['duration_ms']:9.2f} ms    "
                    + ("SUCCESS" if e["outcome"] == "ok" else "ERROR")
                )
                for key in _links:
                    if e.get(key):
                        field(key, e[key])
                walk(e["span_id"], depth + 1)

        walk(root["span_id"], 0)
    if workflow:
        section("MODEL METRICS")
        for label, key in (
            ("Provider", "provider"),
            ("Tokens", "tokens"),
            ("Model attempts", "attempts"),
            ("Tool calls", "tools"),
            ("Retries", "retries"),
            ("Cache hits", "cache_hits"),
        ):
            field(label, workflow.get(key, "unknown"))
    section("DATABASE METRICS")
    field("Queries", db)
    field("Execution time", f"{ms:.2f} ms")
    field("Database errors", total("db_errors"))
    lines.append("-" * 62)
    field("Total latency", f"{latency:.2f} ms")
    field("HTTP status", code)
    lines.append(bar)
    emit("\n".join(lines))
