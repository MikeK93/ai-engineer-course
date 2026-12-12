"""Before/after response-cache section. Public API: `improvement`, `cache_section`, `hit_miss_section`, `cost_section`.

The bench appends this under `# Production`. Eval runs do not read it.
"""


def improvement(before: list[float], after: list[float]) -> float:
    """Fraction faster the second list is. Zero when the first mean is zero."""
    base = sum(before) / len(before)
    if base == 0:
        return 0.0
    return (base - (sum(after) / len(after))) / base


def _savings_plan(measured: float) -> str:
    """Candidate steps and the one measured result. `measured` is the cache table's improvement."""
    return (
        "## -30% plan\n\n"
        "| candidate | expected saving | status |\n"
        "| --- | --- | --- |\n"
        "| response cache | repeated questions skip the model | implemented |\n"
        "| fewer retrieved chunks | shorter prompts, less input | candidate |\n"
        "| skip the judge when the answer cites a span | one fewer model call | candidate |\n\n"
        f"Measured: response cache {measured:.0%} (table above).\n"
    )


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
        + _savings_plan(gain)
    )


def hit_miss_section(
    cold_ms: int,
    miss_p50: int | None,
    miss_p99: int | None,
    hit_p50: int | None,
    hit_p99: int | None,
) -> str:
    """Cold request on its own row. Hit and miss percentiles do not include it."""

    def cell(value: int | None) -> str:
        return "n/a" if value is None else str(value)

    return (
        "Cold request excluded from percentiles.\n\n"
        "| cold | ms |\n"
        "| --- | --- |\n"
        f"| cold | {cold_ms} |\n\n"
        "| | miss p50 | miss p99 | hit p50 | hit p99 |\n"
        "| --- | --- | --- | --- | --- |\n"
        f"| ms | {cell(miss_p50)} | {cell(miss_p99)} | {cell(hit_p50)} | {cell(hit_p99)} |\n"
    )


def _usd(amount: float) -> str:
    """A real zero is the word zero. Any other amount stays dollars to four places."""
    return "zero" if amount == 0 else f"${amount:.4f}"


def cost_section(
    *,
    model: float | None,
    embeddings: float,
    rerank: float,
    judge: float,
    missing: int = 0,
) -> str:
    """Cost per 1000 by component. The price date is `config.PRICE_AS_OF` at call time.

    A missing model usage is not reported as zero. A component that is actually zero is labelled zero.
    """
    import src.agent.app.config as config

    parts = f"query embeddings {_usd(embeddings)}, rerank {_usd(rerank)}, judge {_usd(judge)}"
    if model is None:
        return (
            f"Cost per 1000: usage missing on {missing} model run(s), no cost reported. "
            f"{parts}. as of {config.PRICE_AS_OF}."
        )
    total = model + embeddings + rerank + judge
    return f"Cost per 1000: {_usd(total)} as of {config.PRICE_AS_OF}. model {_usd(model)}, {parts}."


def merge_production_section(existing: str, production: str) -> str:
    """Replace from `# Production` down. Lines above the heading stay unchanged."""
    marker = "# Production"
    idx = existing.find(marker)
    if idx < 0:
        return existing.rstrip() + "\n\n" + production
    prefix = existing[:idx].rstrip()
    return prefix + "\n\n" + production
