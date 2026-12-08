"""Bounded OpenAI-compatible tool transport, configured only through environment."""

import os
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

OUTAGE = "The assistant is temporarily unavailable. Review any result or pending plan shown before retrying."


class ModelUnavailable(Exception):
    pass


@dataclass
class Budget:
    steps: int = 0
    tokens: int = 0
    deadline: float = 0
    limit: int = 16000

    def __post_init__(self):
        self.deadline = self.deadline or time.monotonic() + 30


class LLMClient:
    def __init__(self, transport=None):
        self.transport = transport
        self.model = os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b")
        self.base_url = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
        parsed = urlsplit(self.base_url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ModelUnavailable()

    def complete(self, messages, tools, budget):
        key = os.getenv("GROQ_API_KEY", "").strip()
        remaining = budget.deadline - time.monotonic()
        estimate = (sum(len(str(m.get("content", ""))) for m in messages) + len(str(tools))) // 3
        if (
            not key
            or remaining <= 0
            or budget.steps >= 8
            or estimate + budget.tokens > budget.limit
        ):
            raise ModelUnavailable()
        budget.steps += 1
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.1,
            "max_completion_tokens": min(1024, max(64, budget.limit - budget.tokens - estimate)),
        }
        if self.model.startswith("qwen/"):
            payload.update(reasoning_effort="none", reasoning_format="hidden")
        if tools:
            payload.update(tools=tools, tool_choice="auto", parallel_tool_calls=False)
        try:
            with httpx.Client(
                timeout=httpx.Timeout(min(remaining, 25), connect=min(remaining, 5)),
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
            if choice.get("finish_reason") not in {"stop", "tool_calls"}:
                raise ValueError()
            budget.tokens += int(data.get("usage", {}).get("total_tokens", estimate))
            if budget.tokens > budget.limit:
                raise ValueError()
            return choice["message"]
        except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
            raise ModelUnavailable() from None
