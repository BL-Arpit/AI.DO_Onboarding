"""Environment-configured LLM client with strict JSON-schema tool validation and 1-retry feedback."""

import json
import os
import re

import httpx
from fastapi import HTTPException

DEFAULT_BASE_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_MODEL = "qwen/qwen3.8-27b"
OUTAGE_MESSAGE = "The assistant is temporarily unavailable. No changes were made; please retry."


class LLMClient:
    def __init__(self, transport=None):
        self.transport = transport

    def _config(self):
        key = os.getenv("GROQ_API_KEY", "").strip()
        if not key:
            raise HTTPException(503, OUTAGE_MESSAGE)
        model = os.getenv("GROQ_MODEL", DEFAULT_MODEL).strip()
        if not re.fullmatch(r"[A-Za-z0-9_./-]{1,160}", model):
            raise HTTPException(503, OUTAGE_MESSAGE)
        base_url = os.getenv("LLM_BASE_URL", DEFAULT_BASE_URL).strip() or DEFAULT_BASE_URL
        return key, model, base_url

    def chat(self, messages, tools=None, *, max_tokens=1024, timeout=30.0):
        key, model, base_url = self._config()
        payload = {
            "model": model,
            "messages": messages,
            "temperature": 0.2,
            "max_completion_tokens": max_tokens,
        }
        if model.startswith("qwen/"):
            payload["reasoning_effort"] = os.getenv("GROQ_REASONING_EFFORT", "none")
            payload["reasoning_format"] = "hidden"
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
            payload["parallel_tool_calls"] = False
        try:
            with httpx.Client(timeout=httpx.Timeout(timeout, connect=10), transport=self.transport) as client:
                resp = client.post(
                    base_url,
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                    json=payload,
                )
        except httpx.RequestError:
            raise HTTPException(503, OUTAGE_MESSAGE) from None
        if resp.status_code == 429:
            raise HTTPException(429, OUTAGE_MESSAGE, headers={"Retry-After": "10"})
        if not resp.is_success:
            raise HTTPException(503, OUTAGE_MESSAGE)
        try:
            choice = resp.json()["choices"][0]
            msg = choice["message"]
            if not isinstance(msg, dict):
                raise ValueError("Invalid message")
            return msg
        except (ValueError, KeyError, TypeError, IndexError):
            raise HTTPException(503, OUTAGE_MESSAGE) from None

    def call_with_validation(self, messages, tools, validator, *, max_tokens=1024, timeout=30.0):
        """Call LLM and validate tool calls; retry once with validation error fed back."""
        msg = self.chat(messages, tools=tools, max_tokens=max_tokens, timeout=timeout)
        calls = msg.get("tool_calls") or []
        if not calls:
            return msg, []
        try:
            validated = [validator(c) for c in calls]
            return msg, validated
        except Exception as exc:
            retry_msgs = list(messages) + [
                msg,
                {"role": "tool", "tool_call_id": calls[0].get("id", "call_0"), "content": json.dumps({"validation_error": str(exc)})},
            ]
            msg2 = self.chat(retry_msgs, tools=tools, max_tokens=max_tokens, timeout=timeout)
            calls2 = msg2.get("tool_calls") or []
            if not calls2:
                return msg2, []
            try:
                validated2 = [validator(c) for c in calls2]
                return msg2, validated2
            except Exception:
                raise HTTPException(503, OUTAGE_MESSAGE) from None
