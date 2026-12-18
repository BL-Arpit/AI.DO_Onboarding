"""Emit aggregate workflow counters and timing to standard output."""
from functools import wraps
import json, os, time


def measure(fn):
    @wraps(fn)
    def measured(*args, **kwargs):
        started = time.monotonic()
        stats = dict(
            event="workflow",
            status="failed",
            attempts=0,
            retries=0,
            tools=0,
            cache_hits=0,
        )
        try:
            result = fn(*args, **kwargs, metrics=stats)
            if result.get("error_code"):
                stats["reason"] = result["error_code"]
            return result
        finally:
            if os.getenv("TELEMETRY_ENABLED", "true").lower() not in ("0", "false"):
                stats["duration_ms"] = round(1000 * (time.monotonic() - started))
                print(json.dumps(stats), flush=True)

    return measured
