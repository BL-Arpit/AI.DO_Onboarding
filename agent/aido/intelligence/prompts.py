"""Load the trusted instruction catalog once. Build fresh tool definitions per turn."""
import json
import re
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[3] / "config"


def parse_prompts(text):
    """Parse named Markdown sections and reject duplicate or empty prompt definitions."""
    parts = re.split(r"^## ([\w.]+)\n", text, flags=re.M)
    prompts = {}
    for key, body in zip(parts[1::2], parts[2::2]):
        if key in prompts or not body.strip():
            raise ValueError(f"Duplicate or empty prompt {key}")
        prompts[key] = body.removesuffix("\n\n")
    return prompts


PROMPTS = parse_prompts((CONFIG / "PROMPTS.md").read_text(encoding="utf8"))
TOOL_SCHEMAS = (CONFIG / "tools.json").read_text(encoding="utf8")


def model_tools():
    """Create fresh function schemas with their instructions so turn-specific edits stay isolated."""
    tools = json.loads(TOOL_SCHEMAS)
    for tool in tools:
        fn = tool["function"]
        fn["description"] = PROMPTS["tool." + fn["name"]]
    return tools
