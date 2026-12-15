"""Bounded OpenAI-compatible model transport, independent of business workflows."""

import json
import os
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from app.agent.settings import runtime

OUTAGE = "The assistant is temporarily unavailable. Review any result or pending plan shown before retrying."


class ModelUnavailable(Exception):
    pass


@dataclass
class Budget:
    steps: int = 0
    tokens: int = 0
    deadline: float = 0
    limit: int = 0

    def __post_init__(self):
        settings = runtime()
        self.deadline = self.deadline or time.monotonic() + settings.timeout_seconds
        self.limit = self.limit or settings.max_turn_tokens


def provider_value(generic, legacy, default=""):
    return (os.getenv(generic) or os.getenv(legacy) or default).strip()


class LLMClient:
    def __init__(self, transport=None):
        self.transport = transport
        self.settings = runtime()
        self.model = provider_value("LLM_MODEL", "GROQ_MODEL")
        self.base_url = provider_value(
            "LLM_BASE_URL", "GROQ_BASE_URL", "https://api.groq.com/openai/v1"
        ).rstrip("/")
        parsed = urlsplit(self.base_url)
        local = (
            self.settings.allow_local_http
            and parsed.scheme == "http"
            and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        )
        if (
            (parsed.scheme != "https" and not local)
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ModelUnavailable()

    def complete(self, messages, tools, budget):
        key = provider_value("LLM_API_KEY", "GROQ_API_KEY")
        remaining = budget.deadline - time.monotonic()
        # This is a preflight estimate, not an exact tokenizer count. Provider usage
        # is charged after every call and the shared budget bounds subsequent calls.
        estimate = (
            len(json.dumps({"messages": messages, "tools": tools}, ensure_ascii=False).encode()) + 2
        ) // 3
        available = budget.limit - budget.tokens - estimate
        if (
            not key
            or not self.model
            or remaining <= 0
            or budget.steps >= self.settings.max_steps
            or available <= 0
        ):
            raise ModelUnavailable()
        budget.steps += 1
        payload = dict(self.settings.provider_options)
        payload.update(
            model=self.model,
            messages=messages,
            temperature=self.settings.temperature,
            max_completion_tokens=min(self.settings.max_output_tokens, available),
        )
        if tools:
            payload.update(tools=tools, tool_choice="auto", parallel_tool_calls=False)
        else:
            for field in ("tools", "tool_choice", "parallel_tool_calls"):
                payload.pop(field, None)
        try:
            with httpx.Client(
                timeout=httpx.Timeout(
                    min(remaining, self.settings.request_timeout_seconds),
                    connect=min(remaining, self.settings.connect_timeout_seconds),
                ),
                transport=self.transport,
            ) as client:
                response = client.post(
                    self.base_url + "/chat/completions",
                    headers={"Authorization": "Bearer " + key},
                    json=payload,
                )
            response.raise_for_status()
            data = response.json()
            choice = data["choices"][0]
            if choice.get("finish_reason") not in {"stop", "tool_calls"} or not isinstance(
                choice.get("message"), dict
            ):
                raise ValueError()
            usage = data.get("usage", {}).get("total_tokens")
            budget.tokens += (
                max(0, int(usage))
                if usage is not None
                else estimate + payload["max_completion_tokens"]
            )
            if budget.tokens > budget.limit:
                raise ValueError()
            return choice["message"]
        except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
            raise ModelUnavailable() from None
