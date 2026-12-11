"""Before/after response-cache section. Public API: `improvement`, `cache_section`, `percentile`, `latency_table`, `cost_table`.

The bench appends this under `# Production`. Eval runs do not read it.
"""

import math

from src.agent.app.config import EMBED_USD_PER_1000, JUDGE_USD_PER_1000, RERANK_USD_PER_1000


def improvement(before: list[float], after: list[float]) -> float:
    """Fraction faster the second list is. Zero when the first mean is zero."""
    base = sum(before) / len(before)
    if base == 0:
        return 0.0
    return (base - (sum(after) / len(after))) / base


def cache_section(before_ms: list[float], after_ms: list[float]) -> str:
    """Markdown table for one repeated set. `before_ms` is cache off, `after_ms` is cache on."""
    gain = improvement(before_ms, after_ms)
    return (
        "# Production\n\n"
        "## Response Cache\n\n"
        "| | mean ms |\n"
        "| --- | --- |\n"
        f"| before | {sum(before_ms) / len(before_ms):.1f} |\n"
        f"| after | {sum(after_ms) / len(after_ms):.1f} |\n\n"
        f"Improvement: {gain:.0%}.\n\n"
        "## Minus 30% plan\n\n"
        "Target: cut mean latency and model spend per request by 30%. Savings are estimates until measured.\n\n"
        "| candidate | expected saving | status |\n"
        "| --- | --- | --- |\n"
        "| response cache for stateless repeats | 30-60% on repeated questions | implemented |\n"
        "| lower search top_k and skip rerank on easy queries | 5-10% latency | not done |\n"
        "| shorter system prompt and tool descriptions | 5-10% input tokens | not done |\n"
        "| cheaper model for simple lookups | 20-40% cost | not done |\n\n"
        f"Measured: {gain:.0%} lower mean latency with the response cache on (table above).\n"
    )


def merge_production_section(existing: str, production: str) -> str:
    """Replace from `# Production` down. Lines above the heading stay unchanged."""
    marker = "# Production"
    idx = existing.find(marker)
    if idx < 0:
        return existing.rstrip() + "\n\n" + production
    prefix = existing[:idx].rstrip()
    return prefix + "\n\n" + production


def percentile(values: list[int], pct: float) -> int | None:
    """Nearest-rank percentile. None for an empty list."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(pct / 100 * len(ordered)) - 1)]


def latency_table(rows: list[dict]) -> str:
    """The cold request on its own row, then hit and miss percentiles over the other rows."""
    lines = ["| cold | question | ms |", "| --- | --- | --- |"]
    lines.extend(f"| cold | {row['question']} | {row['ms']} |" for row in rows if row["cold"])
    warm = [row for row in rows if not row["cold"]]
    hit = [int(row["ms"]) for row in warm if row["cached"]]
    miss = [int(row["ms"]) for row in warm if not row["cached"]]

    def cell(values: list[int], pct: float) -> str:
        value = percentile(values, pct)
        return "n/a" if value is None else str(value)

    lines.extend(
        [
            "",
            "| hit p50 | hit p99 | miss p50 | miss p99 |",
            "| --- | --- | --- | --- |",
            f"| {cell(hit, 50)} | {cell(hit, 99)} | {cell(miss, 50)} | {cell(miss, 99)} |",
        ]
    )
    return "\n".join(lines)


def cost_table(*, chat_usd: float, price_date: str) -> str:
    """Cost per 1000 requests by component. Zero components stay in the table, labelled zero."""
    parts = (
        ("chat model", chat_usd),
        ("query embeddings", EMBED_USD_PER_1000),
        ("rerank", RERANK_USD_PER_1000),
        ("judge", JUDGE_USD_PER_1000),
    )
    lines = [f"Cost per 1000 requests, prices checked {price_date}.", "", "| component | USD |", "| --- | --- |"]
    lines.extend(f"| {name} | ${usd:.4f}{' (zero)' if usd == 0 else ''} |" for name, usd in parts)
    lines.append(f"| total | ${sum(usd for _, usd in parts):.4f} |")
    return "\n".join(lines)
