"""Validate the selected live chat/OCR configuration without calling cloud APIs."""
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv

load_dotenv(ROOT / ".env")
from app.chat.groq_provider import DEFAULT_MODEL, _integer
from app.core.config import Settings
from app.extraction.pipeline import DocumentPipeline


def check_chat_config():
    selected = os.getenv("CHAT_PROVIDER", "groq").strip().lower()
    if selected != "groq":
        raise ValueError("This checker validates CHAT_PROVIDER=groq. Use check_local_model.py for local inference.")
    if not os.getenv("GROQ_API_KEY", "").strip():
        raise ValueError("The Groq API key is missing from the server environment.")
    if not re.fullmatch(r"[A-Za-z0-9_./-]{1,160}", os.getenv("GROQ_MODEL", DEFAULT_MODEL).strip()):
        raise ValueError("GROQ_MODEL is invalid.")
    _integer("GROQ_MAX_INPUT_CHARS", 48000, 200000)
    _integer("GROQ_MAX_REPLY_TOKENS", 1536, 8192)


if __name__ == "__main__":
    try:
        settings = Settings.load()
        settings.validate()
        check_chat_config()
        DocumentPipeline(settings).ready()
        print("Local configuration checks passed. Groq configuration is structurally valid; no cloud API request was sent.")
    except Exception as exc:
        print("Configuration check failed: " + str(exc))
        sys.exit(1)
