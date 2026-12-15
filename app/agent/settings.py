"""Typed runtime controls and editable instructions, separate from business adapters."""

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import ROOT
from app.core.deployment import deployment_json


class Runtime(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    history_messages: int = Field(ge=1, le=40)
    history_message_chars: int = Field(ge=100, le=10000)
    max_steps: int = Field(ge=1, le=20)
    max_turn_tokens: int = Field(ge=1000, le=200000)
    max_output_tokens: int = Field(ge=64, le=8192)
    timeout_seconds: float = Field(ge=1, le=120)
    request_timeout_seconds: float = Field(ge=1, le=120)
    connect_timeout_seconds: float = Field(ge=1, le=30)
    temperature: float = Field(ge=0, le=2)
    tool_result_chars: int = Field(ge=1000, le=100000)
    repair_attempts: int = Field(ge=0, le=3)
    retry_after_seconds: int = Field(ge=1, le=120)
    allow_local_http: bool = False
    provider_options: dict = Field(default_factory=dict)


def runtime():
    return Runtime.model_validate(deployment_json("agent-runtime.json"))


def prompt():
    value = (ROOT / "config/agent.md").read_text(encoding="utf-8").strip()
    if not value or len(value) > 20000:
        raise ValueError("Agent instructions must contain 1–20000 characters.")
    return value
