"""Regression checks for the Python pipeline refactor and restored adapters."""
# ruff: noqa: F811

import ast
import io
import json
import shutil

import httpx
import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError

from app.agent.client import Budget, LLMClient, ModelUnavailable
from app.agent.settings import runtime
from app.agent.tools import SCHEMAS
from app.core.config import ROOT, Settings
from app.core.deployment import deployment_json
from app.extraction.pipeline import DocumentPipeline
from tests.test_pure_v2_records import record_world  # noqa: F401


def test_pipeline_has_no_sql_or_business_intent_branches():
    path = ROOT / "app/agent/loop.py"
    tree = ast.parse(path.read_text())
    imports = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert "app.repositories.database" not in imports
    assert "app.services.onboarding" not in imports
    source = path.read_text()
    assert "SELECT " not in source and "INSERT " not in source
    assert 'if "add employee"' not in source
    assert "config/agent.md" not in source  # instructions are loaded through settings
    assert (ROOT / "frontend/src/main.jsx").exists()
    assert not (ROOT / "src/server.js").exists()


def test_deployment_defaults_and_full_tool_registry():
    assert {
        "propose_change",
        "read_saved_facts",
        "open_sheet",
        "generate_document",
        "search_context",
    } <= set(SCHEMAS)
    assert {"government_minimum", "bank_minimum", "fields"} <= set(
        deployment_json("company-defaults.json")
    )
    assert deployment_json("offer-transitions.json")["draft"] == ["sent", "withdrawn"]
    assert runtime().max_steps == deployment_json("agent-runtime.json")["max_steps"]
    for unsafe in ("../.env", "/tmp/config.json", "nested/config.json"):
        with pytest.raises(ValueError):
            deployment_json(unsafe)


def test_runtime_rejects_unbounded_settings(monkeypatch):
    data = deployment_json("agent-runtime.json") | {"max_steps": 100000}
    monkeypatch.setattr("app.agent.settings.deployment_json", lambda _: data)
    with pytest.raises(ValidationError):
        runtime()


def test_generic_provider_aliases_and_provider_options(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "synthetic-generic-key")
    monkeypatch.setenv("LLM_MODEL", "synthetic-model")
    monkeypatch.setenv("LLM_BASE_URL", "https://model.example/v1")
    captured = []

    def reply(request):
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"content": "ready"}}],
                "usage": {"total_tokens": 25},
            },
        )

    client = LLMClient(httpx.MockTransport(reply))
    result = client.complete([{"role": "user", "content": "hello"}], [], Budget())
    assert result["content"] == "ready"
    assert captured[0].url.host == "model.example"
    assert captured[0].headers["Authorization"] == "Bearer synthetic-generic-key"
    payload = json.loads(captured[0].content)
    assert payload["model"] == "synthetic-model"
    assert "reasoning_effort" not in payload


def test_missing_model_and_exhausted_budget_never_call_provider(monkeypatch):
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    monkeypatch.setenv("LLM_API_KEY", "synthetic-key")
    calls = []

    def forbidden(request):
        calls.append(request)
        raise AssertionError("Should not reach provider")

    client = LLMClient(httpx.MockTransport(forbidden))
    with pytest.raises(ModelUnavailable):
        client.complete([{"role": "user", "content": "hi"}], [], Budget())
    monkeypatch.setenv("LLM_MODEL", "synthetic")
    client = LLMClient(httpx.MockTransport(forbidden))
    with pytest.raises(ModelUnavailable):
        client.complete([{"role": "user", "content": "hi"}], [], Budget(tokens=16000))
    assert not calls


def test_remote_plain_http_is_rejected(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://remote.example/v1")
    with pytest.raises(ModelUnavailable):
        LLMClient()


def test_tesseract_extracts_synthetic_pan(monkeypatch):
    if not shutil.which("tesseract"):
        pytest.skip("Local Tesseract binary not installed")
    monkeypatch.setenv("DOCUMENT_MODE", "tesseract")
    monkeypatch.setenv("DOCUMENT_CLASSIFIER", "ocr")
    image = Image.new("RGB", (1800, 1050), "white")
    draw = ImageDraw.Draw(image)
    draw.multiline_text(
        (80, 80),
        "INCOME TAX DEPARTMENT\nGOVT OF INDIA\nPermanent Account Number\nABCDE1234F\nName\nTEST PERSON\nDate of Birth\n01/01/1990",
        fill="black",
        font_size=52,
        spacing=22,
    )
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    image.close()
    pipeline = DocumentPipeline(Settings.load())
    pipeline.ready()
    result = pipeline.process(buffer.getvalue(), "synthetic-pan.png", "PAN_CARD")
    assert result["extraction"]["extraction_source"] != "mock"
    assert result["extraction"]["document_type"] == "PAN_CARD"
    assert "ABCDE1234F" in json.dumps(result)


def test_context_search_without_index_preserves_sql_path(monkeypatch):
    from app.agent.tools import invoke

    # Existence of the optional schema must not force embeddings or Qdrant on startup.
    monkeypatch.setenv("QDRANT_URL", "")
    from app.services.context_index import search

    assert search("department", {"id": "self", "tenant_id": "one", "role": "employee"}) == []
    assert callable(invoke)


def test_master_workbook_preserves_ocr_fields_and_denies_employee(record_world):
    from openpyxl import load_workbook

    from app.repositories.database import connection
    from tests.test_pure_v2_records import browser

    hr, employee = record_world
    with connection() as db:
        db.execute(
            "UPDATE employees SET fields=? WHERE id=?",
            (json.dumps({"PAN_CARD": {"pan_number": "SYNTH1234X"}}), "record-one"),
        )
    response = browser(hr).get("/api/agent/master.xlsx")
    assert response.status_code == 200
    book = load_workbook(io.BytesIO(response.content), read_only=True)
    rows = list(book.active.values)
    assert "PAN_CARD.pan_number" in rows[0]
    assert any("SYNTH1234X" in row for row in rows[1:])
    assert len(rows) == 3
    book.close()
    assert browser(employee).get("/api/agent/master.xlsx").status_code == 403
