"""Validate local configuration without sending mail or calling a model."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv

load_dotenv(ROOT / ".env")
from app.agent.client import LLMClient, provider_value
from app.agent.settings import prompt, runtime
from app.core.config import Settings
from app.extraction.pipeline import DocumentPipeline


def check_chat_config():
    client = LLMClient()
    if not client.model or not provider_value("LLM_API_KEY", "GROQ_API_KEY"):
        raise ValueError("Set LLM_API_KEY and LLM_MODEL (or the existing GROQ aliases).")
    runtime()
    prompt()


if __name__ == "__main__":
    try:
        settings = Settings.load()
        settings.validate()
        check_chat_config()
        DocumentPipeline(settings).ready()
        print("Local configuration is valid. No cloud call was made.")
    except Exception as exc:
        print("Configuration check failed: " + str(exc))
        sys.exit(1)
