"""Read deployer-owned configuration; request/model input cannot select file paths."""

import json

from app.core.config import ROOT


def deployment_json(name):
    if not name.endswith(".json") or "/" in name or "\\" in name:
        raise ValueError("Invalid deployment configuration name.")
    return json.loads((ROOT / "config" / name).read_text(encoding="utf-8"))
