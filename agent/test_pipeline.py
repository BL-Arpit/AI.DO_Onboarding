import ast
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from pipeline import Turn, run

SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "custom_tool",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    }
]


class PipelineTests(unittest.TestCase):
    def test_model_selects_new_tool_from_platform_schema(self):
        calls = []

        def respond(request):
            calls.append(request)
            if request.url.path == "/internal/schema":
                return httpx.Response(200, json={"tools": SCHEMA})
            if request.url.path == "/internal/tools":
                self.assertEqual(
                    request.headers["x-run-capability"], "opaque-run-token"
                )
                self.assertEqual(
                    json.loads(request.content),
                    {"name": "custom_tool", "arguments": {"query": "synthetic"}},
                )
                return httpx.Response(
                    200,
                    json={
                        "rows": [{"value": 42}],
                        "ui": {"kind": "table", "rows": [{"value": 42}]},
                    },
                )
            payload = json.loads(request.content)
            self.assertNotIn("opaque-run-token", json.dumps(payload))
            if payload["messages"][-1]["role"] == "tool":
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {"message": {"content": "The current value is 42."}}
                        ],
                        "usage": {"total_tokens": 20},
                    },
                )
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "tool_calls": [
                                    {
                                        "id": "t",
                                        "type": "function",
                                        "function": {
                                            "name": "custom_tool",
                                            "arguments": '{"query":"synthetic"}',
                                        },
                                    }
                                ]
                            }
                        }
                    ],
                    "usage": {"total_tokens": 20},
                },
            )

        with patch.dict(
            os.environ,
            {
                "SERVICE_SECRET": "x" * 40,
                "LLM_API_KEY": "synthetic-key",
                "LLM_MODEL": "synthetic-model",
            },
        ):
            result = run(
                Turn(
                    capability="opaque-run-token",
                    request="Find the current value",
                    context={},
                ),
                httpx.MockTransport(respond),
            )
        self.assertEqual(result["answer"], "The current value is 42.")
        self.assertEqual(len(result["cards"]), 1)
        self.assertEqual(len(calls), 4)

    def test_proposal_ends_planning_without_any_commit_tool(self):
        def respond(request):
            if request.url.path == "/internal/schema":
                return httpx.Response(200, json={"tools": SCHEMA})
            if request.url.path == "/internal/tools":
                return httpx.Response(
                    200, json={"proposal": "p", "ui": {"kind": "proposal", "id": "p"}}
                )
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "tool_calls": [
                                    {
                                        "id": "t",
                                        "function": {
                                            "name": "custom_tool",
                                            "arguments": '{"query":"change"}',
                                        },
                                    }
                                ]
                            }
                        }
                    ],
                    "usage": {"total_tokens": 20},
                },
            )

        with patch.dict(
            os.environ,
            {
                "SERVICE_SECRET": "x" * 40,
                "LLM_API_KEY": "synthetic-key",
                "LLM_MODEL": "synthetic-model",
            },
        ):
            result = run(
                Turn(capability="token", request="Make a change", context={}),
                httpx.MockTransport(respond),
            )
        self.assertEqual(result["cards"][0]["kind"], "proposal")

    def test_python_is_only_the_pipeline(self):
        source = Path(__file__).with_name("pipeline.py").read_text()
        tree = ast.parse(source)
        names = {
            a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
        }
        self.assertFalse(
            names.intersection(
                {"sqlite3", "psycopg", "pymongo", "pytesseract", "openpyxl"}
            )
        )
        self.assertNotIn("employee.create", source)
        self.assertNotIn("onboarding.submit", source)
        self.assertNotIn("SELECT ", source)


if __name__ == "__main__":
    unittest.main()
