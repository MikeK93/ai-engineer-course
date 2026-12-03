"""Tool specs and the descriptions file. The model-facing text is not in Python."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.agent.tools.calculate import CALCULATE, CalcResult
from src.agent.tools.property_metrics import PROPERTY_METRICS, PropertyMetricsResult
from src.agent.tools.registry import Args, ToolSpec, build_specs, evidence_result_models, load_descriptions
from src.agent.tools.search_corpus import SearchHit, SearchHits

ROOT = Path(__file__).resolve().parents[2]


class ToyArgs(Args):
    query: str
    k: int = 1


class ToyResult(Args):
    text: str


TOY = ToolSpec(name="toy", args_model=ToyArgs, tool_result=ToyResult, safe=True, side_effect=False)


def test_evidence_result_models_keeps_only_provides_evidence_specs():
    from src.agent.tools.search_corpus import SEARCH_CORPUS

    plain = ToolSpec(
        name="plain",
        args_model=ToyArgs,
        tool_result=ToyResult,
        safe=True,
        side_effect=False,
        provides_evidence=False,
    )
    assert evidence_result_models((SEARCH_CORPUS, plain, CALCULATE)) == {
        SEARCH_CORPUS.name: SEARCH_CORPUS.tool_result
    }
    assert evidence_result_models((plain, CALCULATE)) == {}


_HIT = {
    "chunk_id": "html__doc#0",
    "source": "om.pdf",
    "section": "Summary",
    "as_of": "2024-01-01",
    "text": "Rent is 2.",
}


def test_tool_results_accept_a_valid_payload_and_reject_a_renamed_field():
    """A success payload matches the model. A renamed field is not a success, and neither is an error value."""
    from src.agent.tools.search_corpus import SEARCH_CORPUS

    hit = SearchHit.model_validate(_HIT)
    assert hit.as_of == "2024-01-01"
    renamed_hit = {**_HIT, "date": _HIT["as_of"]}
    del renamed_hit["as_of"]
    with pytest.raises(ValidationError):
        SearchHit.model_validate(renamed_hit)

    second = {**_HIT, "chunk_id": "html__doc#1", "text": "Twelve units."}
    hits = SearchHits.model_validate([_HIT, second])
    assert [item.chunk_id for item in hits.root] == ["html__doc#0", "html__doc#1"]
    assert SearchHits.model_validate([]).root == []
    with pytest.raises(ValidationError):
        SearchHits.model_validate(_HIT)
    with pytest.raises(ValidationError):
        SearchHits.model_validate([renamed_hit])
    with pytest.raises(ValidationError):
        SearchHits.model_validate([{**_HIT, "score": 1}])

    calc = CalcResult.model_validate({"expression": "1+1", "result": 2})
    assert calc.result == 2
    with pytest.raises(ValidationError):
        CalcResult.model_validate({"expression": "1+1", "value": 2})

    metrics = PropertyMetricsResult.model_validate({"operation": "noi", "value": 75})
    assert metrics.value == 75
    with pytest.raises(ValidationError):
        PropertyMetricsResult.model_validate({"operation": "noi", "amount": 75})
    with pytest.raises(ValidationError):
        PropertyMetricsResult.model_validate(
            {"code": "zero_price", "field": "price", "message": "price is zero"}
        )

    assert SEARCH_CORPUS.tool_result is SearchHits
    assert CALCULATE.tool_result is CalcResult
    assert PROPERTY_METRICS.tool_result is PropertyMetricsResult
    assert hit is not None and calc is not None and metrics is not None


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
        "remember",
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
    assert "remember" in changelog


def test_v2_descriptions_are_at_least_ten_words_and_name_the_split():
    from src.agent.tools.calculate import CALCULATE
    from src.agent.tools.property_metrics import PROPERTY_METRICS
    from src.agent.tools.search_corpus import SEARCH_CORPUS

    data = load_descriptions("v2")
    assert set(data) == {
        "search_corpus",
        "calculate",
        "property_metrics",
        "remember",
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


def test_submit_offer_spec_is_side_effect_and_rejects_bad_args():
    from pydantic import ValidationError

    from src.agent.tools.offer import SUBMIT_OFFER, OfferArgs, submit_offer

    assert SUBMIT_OFFER.name == "submit_offer"
    assert SUBMIT_OFFER.side_effect is True
    assert SUBMIT_OFFER.safe is False
    assert set(OfferArgs.model_fields) == {"property", "price", "terms"}
    assert "key" not in OfferArgs.model_json_schema()["properties"]
    assert "session_id" not in OfferArgs.model_json_schema()["properties"]

    for bad in (
        {"property": "", "price": 100, "terms": "all cash"},
        {"property": "   ", "price": 100, "terms": "all cash"},
        {"property": "1028", "price": 100, "terms": ""},
        {"property": "1028", "price": 100, "terms": "   "},
        {"property": "1028", "price": 0, "terms": "all cash"},
        {"property": "1028", "price": -1, "terms": "all cash"},
        {"property": "1028", "price": 100, "terms": "all cash", "key": "x"},
    ):
        try:
            OfferArgs.model_validate(bad)
        except ValidationError:
            pass
        else:
            raise AssertionError(bad)

    class MemoryLedger:
        def __init__(self) -> None:
            self.records: list[dict] = []

        def append(self, record: dict) -> None:
            self.records.append(dict(record))

        def find(self, key: str) -> dict | None:
            return None

    assert (
        submit_offer("1028", 100, "all cash", ledger=MemoryLedger(), session_id="s1") == "created"
    )


def test_v5_submit_offer_asks_when_fields_are_missing_and_v4_is_unchanged():
    v4 = load_descriptions("v4")
    v5 = load_descriptions("v5")
    assert v4["submit_offer"]["description"] == (
        "Record an offer only after the user states the property, price, and terms."
    )
    folded = " ".join(v5["submit_offer"]["description"].lower().split())
    assert "ask" in folded
    assert "missing" in folded or "do not invent" in folded
    assert "do not invent" in folded
    assert v5["request_more_details"] == v4["request_more_details"]
    system_v4 = (ROOT / "prompts" / "agent" / "v4" / "system.txt").read_text(encoding="utf-8")
    system_v5 = (ROOT / "prompts" / "agent" / "v5" / "system.txt").read_text(encoding="utf-8")
    assert system_v5 == system_v4
    changelog = (ROOT / "prompts" / "agent" / "CHANGELOG.md").read_text(encoding="utf-8").lower()
    assert "v5" in changelog
    assert "submit_offer" in changelog


def test_v8_system_requires_exact_tool_digits_question_mark_and_not_found_marker():
    system = (ROOT / "prompts" / "agent" / "v8" / "system.txt").read_text(encoding="utf-8")
    folded = " ".join(system.lower().split())
    assert "exactly as printed" in folded or "paste that tool return text" in folded
    assert "question mark" in folded
    assert "not in the documents" in folded
    assert load_descriptions("v8") == load_descriptions("v6")
    changelog = (ROOT / "prompts" / "agent" / "CHANGELOG.md").read_text(encoding="utf-8").lower()
    assert "v8" in changelog
    assert "not in the documents" in changelog


def test_v9_system_softens_eval_shaped_rules_and_is_latest():
    from src.agent.app.wiring import _latest_prompt

    system = (ROOT / "prompts" / "agent" / "v9" / "system.txt").read_text(encoding="utf-8")
    folded = " ".join(system.lower().split())
    assert "same numeric value" in folded
    assert "silently round" in folded or "do not silently round" in folded
    assert "clarifying question" in folded
    assert "question mark" not in folded
    assert "not in the documents" in folded
    assert "exactly:" not in folded
    assert "at most 2" not in folded
    assert "runtime" in folded or "limit stops you" in folded
    assert "plain language" in folded or "capabilities" in folded
    assert "tool registry" in folded or "parameter schemas" in folded
    v9 = load_descriptions("v9")
    assert "later instruction" not in json.dumps(v9).lower()
    assert "after the user asked" in v9["request_more_details"]["params"]["title"].lower()
    assert "after the user asked" in v9["submit_offer"]["params"]["property"].lower()
    changelog = (ROOT / "prompts" / "agent" / "CHANGELOG.md").read_text(encoding="utf-8").lower()
    assert "v9" in changelog
    assert "product" in changelog and "eval" in changelog
    assert _latest_prompt() == "v9"

