"""Client SSE timings. Cache hits are not live TTFT. Tool progress is a separate clock."""

import json
from pathlib import Path

import pytest

from evals.stream_ttft import (
    format_report,
    live_ttft_ms,
    median_ms,
    observe,
    parse_frame,
    provider_ttft_ms,
    run_stream_ttft,
    take_events,
)


def test_each_socket_chunk_keeps_its_own_clock():
    pending, first = take_events(
        "",
        b'event: tool_start\ndata: {"id": "1", "name": "search_corpus"}\n\n',
        400,
    )
    _pending, second = take_events(
        pending,
        b'event: draft_delta\ndata: {"text": "Hi"}\n\n',
        1200,
    )
    assert first[0][0] == "tool_start" and first[0][2] == 400
    assert second[0][0] == "draft_delta" and second[0][2] == 1200


def test_parse_frame_skips_heartbeat_and_reads_draft():
    assert parse_frame(": heartbeat") is None
    kind, payload = parse_frame('event: draft_delta\ndata: {"text": "Hi"}')
    assert kind == "draft_delta"
    assert payload == {"text": "Hi"}


def test_cache_hit_is_excluded_from_live_ttft_and_tool_time_is_not_ttft():
    live = observe(
        [
            ("tool_start", {"id": "1", "name": "search_corpus"}, 400),
            ("draft_delta", {"text": "The price"}, 1200),
            ("done", {"stop": "answer", "answer": "The price", "cached": False}, 2000),
        ]
    )
    hit = observe(
        [
            ("done", {"stop": "answer", "answer": "The price", "cached": True}, 30),
        ]
    )
    assert live["ttft_ms"] == 1200
    assert live["tool_start_ms"] == 400
    assert live["cached"] is False
    assert hit["cached"] is True
    assert hit["ttft_ms"] is None
    assert hit["tool_start_ms"] is None
    rows = [
        {**live, "provider_first_delta_ms": 90},
        {**hit, "provider_first_delta_ms": 1},
    ]
    assert live_ttft_ms(rows) == [1200]
    text = format_report(
        tag="t",
        url="http://127.0.0.1:9",
        model="m",
        route="POST /ask/stream",
        rows=rows,
    )
    assert "median 1200 ms" in text
    assert "Cache hits excluded from live TTFT: 1" in text
    assert "median 400 ms" in text.split("## First tool progress")[1].split("## Provider")[0]
    assert "median 90 ms" in text.split("## Provider first-delta")[1]


def test_cached_flag_with_a_draft_is_still_a_live_ttft():
    row = observe(
        [
            ("draft_delta", {"text": "x"}, 50),
            ("done", {"stop": "answer", "answer": "x", "cached": True}, 80),
        ]
    )
    assert row["cached"] is False
    assert row["ttft_ms"] == 50


def test_provider_ttft_reads_only_appended_log_lines(tmp_path):
    path = tmp_path / "log_old.json"
    old = (json.dumps({"trace": {"question": "old", "ttft_ms": 5}}) + "\n").encode()
    path.write_bytes(old)
    before = {"log_old.json": len(old)}
    extra = (json.dumps({"trace": {"question": "price?", "ttft_ms": 180}}) + "\n").encode()
    with path.open("ab") as handle:
        handle.write(extra)
    assert provider_ttft_ms(tmp_path, before, "price?") == 180
    assert provider_ttft_ms(tmp_path, before, "other") is None
    assert median_ms([]) is None
    assert median_ms([30, 10, 20]) == 20


def test_run_requires_questions_model_and_route_from_the_caller():
    with pytest.raises(SystemExit, match="no questions"):
        run_stream_ttft(
            tag="t",
            url="http://127.0.0.1:9",
            questions=(),
            model="m",
            route="POST /ask/stream",
        )
    with pytest.raises(SystemExit, match="model is missing"):
        run_stream_ttft(
            tag="t",
            url="http://127.0.0.1:9",
            questions=("price?",),
            model="  ",
            route="POST /ask/stream",
        )
    with pytest.raises(SystemExit, match="route is missing"):
        run_stream_ttft(
            tag="t",
            url="http://127.0.0.1:9",
            questions=("price?",),
            model="m",
            route=" ",
        )


def test_cli_takes_questions_and_model_from_the_caller_only():
    from argparse import Namespace

    from main import _stream_ttft_inputs

    bare = Namespace(sample=None, question=None, model=None, route=None)
    with pytest.raises(SystemExit, match="pass --question"):
        _stream_ttft_inputs(bare)

    flags = Namespace(
        sample=None,
        question=["  one  ", "two"],
        model=" caller/model ",
        route=" POST /ask/stream ",
    )
    questions, model, route = _stream_ttft_inputs(flags)
    assert questions == ("one", "two")
    assert model == "caller/model"
    assert route == "POST /ask/stream"

    from_file = Namespace(
        sample=str(Path(__file__).with_name("stream_ttft_sample.json")),
        question=None,
        model=None,
        route=None,
    )
    questions, model, route = _stream_ttft_inputs(from_file)
    assert len(questions) == 3
    assert model == "openrouter/openai/gpt-4o-mini"
    assert route == "POST /ask/stream"


def test_gateway_log_dir_stays_under_evals_runs(monkeypatch):
    from evals.stream_ttft import gateway_log_dir

    monkeypatch.delenv("GATEWAY_LOG_DIR", raising=False)
    repo = Path(__file__).resolve().parents[2]
    assert gateway_log_dir() == repo / "evals" / "runs" / "gateway"


def test_sample_lives_beside_the_tests_and_not_in_the_gateway():
    sample = json.loads(Path(__file__).with_name("stream_ttft_sample.json").read_text(encoding="utf-8"))
    questions = sample["questions"]
    assert questions == [
        "What monthly lease rate does the industrial brochure state as Lease Rate/Mo for the 2,702 SF space?",
        "What building size in square feet is listed for 5301 E 39th Ave in Denver?",
        "What lease rate per square foot per month is listed for 600 Coolidge Dr in Folsom?",
    ]
    assert sample["model"] == "openrouter/openai/gpt-4o-mini"
    assert sample["route"] == "POST /ask/stream"
    app = Path(__file__).resolve().parents[2] / "src" / "agent" / "app"
    assert not (app / "stream_ttft.py").exists()
    gateway = "\n".join(path.read_text(encoding="utf-8") for path in app.rglob("*.py"))
    for question in questions:
        assert question not in gateway
