"""Tool specs and the descriptions file. The model-facing text is not in Python."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.agent.tools.registry import Args, ToolSpec, build_specs, load_descriptions

ROOT = Path(__file__).resolve().parents[2]


class ToyArgs(Args):
    query: str
    k: int = 1


class ToyResult(Args):
    text: str


TOY = ToolSpec(name="toy", args_model=ToyArgs, result_model=ToyResult, safe=True, side_effect=False)


def test_missing_description_file_raises(tmp_path: Path):
    with pytest.raises(ValueError):
        load_descriptions("v1", directory=tmp_path)


def test_missing_description_field_raises(tmp_path: Path):
    (tmp_path / "tools-v9.json").write_text(
        json.dumps({"toy": {"params": {"query": "query"}}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        load_descriptions("v9", directory=tmp_path)


def test_args_base_forbids_extra_fields():
    with pytest.raises(ValidationError):
        ToyArgs(query="price", other=1)


def test_build_specs_uses_the_file_and_rejects_a_missing_param():
    descriptions = {
        "toy": {
            "description": "A toy search.",
            "params": {"query": "what to find", "k": "how many"},
        }
    }
    specs = build_specs([TOY], descriptions)
    assert [spec["type"] for spec in specs] == ["function"]
    function = specs[0]["function"]
    assert function["name"] == "toy"
    assert function["description"] == "A toy search."
    params = function["parameters"]
    assert set(params["properties"]) == {"query", "k"}
    assert params["required"] == ["query"]
    assert params["properties"]["query"]["description"] == "what to find"
    assert params["properties"]["k"]["description"] == "how many"
    assert params["additionalProperties"] is False
    assert "title" not in json.dumps(specs)

    broken = {"toy": {"description": "A toy search.", "params": {"query": "what to find"}}}
    with pytest.raises(ValueError):
        build_specs([TOY], broken)


def test_v1_descriptions_load_including_property_metrics():
    data = load_descriptions("v1")
    assert set(data) == {
        "search_corpus",
        "calculate",
        "property_metrics",
        "request_more_details",
        "submit_offer",
    }
    for name, entry in data.items():
        assert "\n" not in entry["description"]
        assert len(entry["description"].split()) < 8, name
        assert isinstance(entry["params"], dict)
    system = (ROOT / "prompts" / "agent" / "v1" / "system.txt").read_text(encoding="utf-8").strip()
    assert "\n" not in system
    assert "request_more_details" in system
    assert "submit_offer" in system
    changelog = (ROOT / "prompts" / "agent" / "CHANGELOG.md").read_text(encoding="utf-8").lower()
    assert "v1" in changelog
    assert "weak" in changelog
    assert "request_more_details" in changelog
    assert "submit_offer" in changelog


def test_v2_descriptions_are_at_least_ten_words_and_name_the_split():
    from src.agent.adapters.local_tools import SEARCH_CORPUS
    from src.agent.tools.calculate import CALCULATE
    from src.agent.tools.property_metrics import PROPERTY_METRICS

    data = load_descriptions("v2")
    assert set(data) == {
        "search_corpus",
        "calculate",
        "property_metrics",
        "request_more_details",
        "submit_offer",
    }
    for name, entry in data.items():
        assert len(entry["description"].split()) >= 10, name
    specs = build_specs([SEARCH_CORPUS, CALCULATE, PROPERTY_METRICS], data)
    assert [item["function"]["name"] for item in specs] == [
        "search_corpus",
        "calculate",
        "property_metrics",
    ]
    system = (ROOT / "prompts" / "agent" / "v2" / "system.txt").read_text(encoding="utf-8")
    folded = " ".join(system.lower().split())
    assert "calculate" in folded and "arithmetic" in folded
    assert "property_metrics" in folded
    assert "cite the chunk ids" in folded
    assert "at most 2" in folded
    assert "do not put an irr" in folded and "calculate" in folded
    assert "search" not in data["property_metrics"]["description"].lower()
    blob = system + json.dumps(data)
    for leaked in ("1189900", "237980", "158410", "7937", "36.68", "126000", "51410"):
        assert leaked not in blob
    changelog = (ROOT / "prompts" / "agent" / "CHANGELOG.md").read_text(encoding="utf-8").lower()
    assert "v2" in changelog
    assert "neutral" in changelog
