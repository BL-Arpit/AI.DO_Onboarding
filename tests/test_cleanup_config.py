"""The operational checker validates live provider settings without network IO."""
import runpy
from pathlib import Path

import pytest


def test_config_checker_uses_groq_without_legacy_provider_or_network(monkeypatch):
    from app.chat import providers
    monkeypatch.setattr(providers, 'load_config', lambda *args: pytest.fail('Legacy provider stack used'))
    monkeypatch.setenv('CHAT_PROVIDER', 'groq')
    monkeypatch.setenv('GROQ_API_KEY', 'synthetic-key')
    monkeypatch.setenv('GROQ_MODEL', 'qwen/qwen3.8-27b')
    check = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/check_config.py'))['check_chat_config']
    check()
    monkeypatch.setenv('GROQ_API_KEY', '')
    with pytest.raises(ValueError, match='Groq API key is missing'):
        check()
    monkeypatch.setenv('GROQ_API_KEY', 'synthetic-key')
    monkeypatch.setenv('GROQ_MODEL', 'bad model')
    with pytest.raises(ValueError, match='GROQ_MODEL is invalid'):
        check()
