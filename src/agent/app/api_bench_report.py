"""Before/after response-cache section. Public API: `improvement`, `cache_section`, `percentile`, `latency_table`.

The bench appends this under `# Production`. Eval runs do not read it.
"""

import math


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
        f"Improvement: {gain:.0%}.\n"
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
