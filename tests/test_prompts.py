from aido.intelligence.prompts import PROMPTS, model_tools, parse_prompts
import pytest


def test_catalog():
    names = [t["function"]["name"] for t in model_tools()]
    assert len(names) == len(set(names))
    assert set(PROMPTS) == {
        "company", "schema", "greeting", "workspace", "identity", "panel",
        "discover_override", "tool.query_company_table",
    } | {"tool." + name for name in names}


def test_tool_isolation():
    first = model_tools()
    first[0]["function"]["parameters"]["properties"]["private"] = {}
    assert "private" not in model_tools()[0]["function"]["parameters"]["properties"]


@pytest.mark.parametrize("source", ["## a\ntext\n\n## a\nother", "## a\n "])
def test_invalid_section(source):
    with pytest.raises(ValueError):
        parse_prompts(source)
