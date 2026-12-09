"""Before/after response-cache section. Public API: `improvement`, `cache_section`.

The bench appends this under `# Production`. Eval runs do not read it.
"""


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
