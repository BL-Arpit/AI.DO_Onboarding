"""Private audit trace adapter; credentials and confirmation tokens are redacted."""

import os
import secrets
import time

from app.engine.storage import encode
from app.repositories.database import connection


def save(thread, state, actor, context, trace, messages, budget):
    trace.update(messages=messages, steps=budget.steps, tokens=budget.tokens)
    encoded = encode(trace)
    for name in (
        "LLM_API_KEY",
        "GROQ_API_KEY",
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
        "ANTHROPIC_API_KEY",
    ):
        secret = os.getenv(name, "")
        if secret:
            encoded = encoded.replace(secret, "[redacted]")
    for proposal in (context.get("pending"), state.get("agent_pending")):
        if proposal and proposal.get("token"):
            encoded = encoded.replace(proposal["token"], "[confirmation-token]")
    with connection() as db:
        db.execute(
            "INSERT INTO agent_traces VALUES(?,?,?,?,?,?)",
            (
                secrets.token_hex(16),
                actor["tenant_id"],
                actor["id"],
                thread.get("_id", ""),
                encoded,
                time.time(),
            ),
        )
