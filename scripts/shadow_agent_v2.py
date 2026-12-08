#!/usr/bin/env python3
"""Run the reproducible partial shadow suite; exit 2 until every cutover gate passes."""

import json
import os
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
output = root / "docs/refactor/verification/shadow.json"
result = subprocess.run(
    [sys.executable, "-m", "pytest", "tests/test_agent_v2_shadow.py", "-q", "--timeout=40"],
    cwd=root,
    env={**os.environ, "AGENT_V2_SHADOW_OUTPUT": str(output)},
)
if result.returncode:
    raise SystemExit(result.returncode)
report = json.loads(output.read_text())
print(
    json.dumps(
        {
            "report": str(output.relative_to(root)),
            "cutover_allowed": report["cutover_allowed"],
            "unmatched": len(report["unmatched_required_scenarios"]),
        }
    )
)
raise SystemExit(0 if report["cutover_allowed"] else 2)
