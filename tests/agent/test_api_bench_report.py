"""Response-cache before/after on fixture timings. No live model."""

from src.agent.app.api_bench_report import cache_section, improvement


def test_fixture_summaries_improve_by_at_least_30_percent():
    before = [100.0] * 20
    after = [60.0] * 20
    assert improvement(before, after) >= 0.30
    text = cache_section(before, after)
    assert text.startswith("# Production")
    assert "40%" in text
