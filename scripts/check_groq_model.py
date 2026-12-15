"""Opt-in synthetic provider probe; never executes business actions."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.agent.client import Budget, LLMClient, ModelUnavailable, provider_value

if __name__ == "__main__":
    if not provider_value("LLM_API_KEY", "GROQ_API_KEY"):
        raise SystemExit("Set LLM_API_KEY and LLM_MODEL in the server environment.")
    try:
        reply = LLMClient().complete(
            [{"role": "user", "content": "Reply with the word ready."}], [], Budget()
        )
    except ModelUnavailable:
        raise SystemExit(
            "Provider probe failed. Check model access and server configuration."
        ) from None
    print("Provider responded:", str(reply.get("content", ""))[:120])
