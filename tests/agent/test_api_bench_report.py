"""Response-cache before/after on fixture timings. No live model."""

from src.agent.app.api_bench_report import cache_section, hit_miss_section, improvement, merge_production_section


def test_fixture_summaries_improve_by_at_least_30_percent():
    before = [100.0] * 20
    after = [60.0] * 20
    assert improvement(before, after) >= 0.30
    text = cache_section(before, after)
    assert text.startswith("# Production")
    assert "40%" in text


def test_cost_section_lists_each_component_and_config_date(monkeypatch):
    monkeypatch.setattr("src.agent.app.config.PRICE_AS_OF", "2030-01-02")
    from src.agent.app.api_bench_report import cost_section

    text = cost_section(model=1.5, embeddings=0.0, rerank=0.0, judge=0.25)
    assert "as of 2030-01-02" in text
    assert "model $1.5000" in text
    assert "query embeddings $0.0000" in text
    assert "rerank $0.0000" in text
    assert "judge $0.2500" in text
    assert "Cost per 1000: $1.7500" in text


def test_hit_miss_section_keeps_cold_out_of_percentiles():
    text = hit_miss_section(999, 10, 20, 1, 2)
    assert "| cold | 999 |" in text
    assert "| ms | 10 | 20 | 1 | 2 |" in text
    assert "miss p50" in text and "hit p99" in text
    assert "999" not in text.split("miss p50", 1)[1]


def test_production_plan_marks_response_cache_and_matches_the_table():
    text = cache_section([100.0] * 20, [70.0] * 20)
    assert "Improvement: 30%." in text
    assert "Measured: response cache 30% (table above)." in text
    assert "fewer retrieved chunks" in text
    assert "skip the judge" in text
    implemented = [line for line in text.splitlines() if line.startswith("|") and "implemented" in line]
    assert len(implemented) == 1
    assert "response cache" in implemented[0]


def test_merge_production_section_keeps_prefix():
    existing = "# HW03\n\nkeep this paragraph.\n\n# Production\n\n## Old\n\nstale\n"
    fresh = "# Production\n\n## Response Cache\n\nnew bench\n"
    merged = merge_production_section(existing, fresh)
    assert merged.startswith("# HW03\n\nkeep this paragraph.")
    assert "stale" not in merged
    assert "new bench" in merged
    assert merged.count("# Production") == 1
