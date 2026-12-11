"""Response-cache before/after on fixture timings. No live model."""

from src.agent.app.api_bench_report import cache_section, hit_miss_section, improvement, merge_production_section


def test_fixture_summaries_improve_by_at_least_30_percent():
    before = [100.0] * 20
    after = [60.0] * 20
    assert improvement(before, after) >= 0.30
    text = cache_section(before, after)
    assert text.startswith("# Production")
    assert "40%" in text


def test_hit_miss_section_keeps_cold_out_of_percentiles():
    text = hit_miss_section(999, 10, 20, 1, 2)
    assert "| cold | 999 |" in text
    assert "| ms | 10 | 20 | 1 | 2 |" in text
    assert "miss p50" in text and "hit p99" in text
    assert "999" not in text.split("miss p50", 1)[1]


def test_merge_production_section_keeps_prefix():
    existing = "# HW03\n\nkeep this paragraph.\n\n# Production\n\n## Old\n\nstale\n"
    fresh = "# Production\n\n## Response Cache\n\nnew bench\n"
    merged = merge_production_section(existing, fresh)
    assert merged.startswith("# HW03\n\nkeep this paragraph.")
    assert "stale" not in merged
    assert "new bench" in merged
    assert merged.count("# Production") == 1
