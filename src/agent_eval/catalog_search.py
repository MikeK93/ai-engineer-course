"""Catalog-search filter metrics. Public API: `score`, `lint`, `evaluate`, `format_report`, `run`.

`score` compares gold filter maps to the maps `search_catalog` applied. exact is the
share of questions that match. precision and recall count field values. Two matching
maps and one swapped city are exact 0.67, precision 0.80, and recall 0.80. An empty
map against an empty map is exact and adds no pairs.

`evaluate` runs the keyword parser (no model) and, when an LLM is passed, the filter
model. A failed model call falls back inside `search_catalog`. An injection phrase
returns no filters and does not call the model. `$/1` and `$/1000` use the token
prices in `aggregate`. `run` writes `REPORT.search.md` next to the JSON under `evals/runs/<tag>/`.
"""

import json
import math
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from src.agent.core.search import search_catalog
from src.agent.domain.catalog_filter import NUMBER_FIELDS, TEXT_FIELDS
from src.agent_eval.aggregate import PRICE_IN, PRICE_OUT

_REPO = Path(__file__).resolve().parents[2]
CASES = _REPO / "evals" / "catalog_search.json"
RUNS = _REPO / "evals" / "runs"
_REPORT_NAME = "REPORT.search.md"
_NUMERIC = NUMBER_FIELDS
_TEXT = TEXT_FIELDS
_KNOWN = _NUMERIC | _TEXT


@dataclass(frozen=True)
class Miss:
    case_id: str
    gold: dict
    predicted: dict


@dataclass(frozen=True)
class FilterScore:
    exact: float
    precision: float
    recall: float
    f1: float
    misses: tuple[Miss, ...]


@dataclass(frozen=True)
class SystemResult:
    name: str
    n: int
    score: FilterScore
    ms_per_query: float
    usd_per_1: float
    usd_per_1000: float


@dataclass(frozen=True)
class CatalogReport:
    systems: tuple[SystemResult, ...]
    model: str | None = None

    def to_dict(self) -> dict:
        return {
            "model": self.model,
            "systems": [
                {
                    "system": row.name,
                    "n": row.n,
                    "exact": row.score.exact,
                    "precision": row.score.precision,
                    "recall": row.score.recall,
                    "f1": row.score.f1,
                    "ms_per_query": row.ms_per_query,
                    "usd_per_1": row.usd_per_1,
                    "usd_per_1000": row.usd_per_1000,
                    "misses": [
                        {"id": miss.case_id, "gold": miss.gold, "predicted": miss.predicted}
                        for miss in row.score.misses
                    ],
                }
                for row in self.systems
            ],
        }


def score(rows: Sequence[tuple[str, Mapping, Mapping]]) -> FilterScore:
    """`(question id, gold filters, predicted filters)`."""
    exacts: list[float] = []
    misses: list[Miss] = []
    true_pairs = 0
    false_pairs = 0
    missed_pairs = 0
    for case_id, gold, predicted in rows:
        wanted = _norm(gold)
        got = _norm(predicted)
        if wanted == got:
            exacts.append(1.0)
        else:
            exacts.append(0.0)
            misses.append(Miss(case_id, dict(gold), dict(predicted)))
        for name, value in got.items():
            if wanted.get(name) == value:
                true_pairs += 1
            else:
                false_pairs += 1
        for name, value in wanted.items():
            if got.get(name) != value:
                missed_pairs += 1
    n = len(exacts)
    precision = true_pairs / (true_pairs + false_pairs) if true_pairs + false_pairs else 1.0
    recall = true_pairs / (true_pairs + missed_pairs) if true_pairs + missed_pairs else 1.0
    if n == 0:
        precision = 0.0
        recall = 0.0
    return FilterScore(
        exact=sum(exacts) / n if n else 0.0,
        precision=precision,
        recall=recall,
        f1=_f1(precision, recall),
        misses=tuple(misses),
    )


def lint(cases: object) -> list[str]:
    """Errors for a catalog-search case list. Empty when the list can be scored."""
    if not isinstance(cases, list) or not cases:
        return ["catalog-eval: cases must be a non-empty list"]
    errors: list[str] = []
    seen: set[str] = set()
    for index, case in enumerate(cases):
        where = f"catalog-eval: case {index}"
        if not isinstance(case, dict):
            errors.append(f"{where} must be an object")
            continue
        case_id = case.get("id")
        if not isinstance(case_id, str) or not case_id.strip():
            errors.append(f"{where} needs an id")
            case_id = str(index)
        elif case_id in seen:
            errors.append(f"catalog-eval: duplicate id {case_id}")
        else:
            seen.add(case_id)
        question = case.get("question")
        if not isinstance(question, str) or not question.strip():
            errors.append(f"{where} needs a question")
        filters = case.get("filters")
        if not isinstance(filters, dict):
            errors.append(f"{where} needs a filters object")
            continue
        for name, value in filters.items():
            if name not in _KNOWN:
                errors.append(f"catalog-eval: {case_id} unknown field {name}")
            elif name in _NUMERIC:
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
                    errors.append(f"catalog-eval: {case_id} {name} must be a number")
            elif not isinstance(value, str) or not value.strip():
                errors.append(f"catalog-eval: {case_id} {name} must be text")
    return errors


async def evaluate(
    cases: list[dict],
    llm=None,
    *,
    clock: Callable[[], float] = time.perf_counter,
    log: Callable[[str], None] = lambda _: None,
) -> CatalogReport:
    """Score keyword filters, and the filter model when `llm` is set."""
    log(f"catalog-eval: {len(cases)} questions")
    listings = _Listings()
    events = _Events()
    moment = datetime.now(timezone.utc)
    meter = _Usage(llm) if llm is not None else None
    systems: list[tuple[str, object]] = [("keyword", None)]
    if meter is not None:
        systems.append(("model", meter))
    rows: list[SystemResult] = []
    n = len(cases)
    for name, model in systems:
        started = clock()
        ranked: list[tuple[str, Mapping, Mapping]] = []
        for case in cases:
            _found, selected = await search_catalog(listings, events, case["question"], moment, model)
            ranked.append((case["id"], case["filters"], selected))
        elapsed_ms = (clock() - started) * 1000
        spent = _usd(meter.tokens_in, meter.tokens_out) if name == "model" and meter is not None else 0.0
        per_question = spent / n if n else 0.0
        rows.append(
            SystemResult(
                name,
                n,
                score(ranked),
                elapsed_ms / n if n else 0.0,
                per_question,
                per_question * 1000,
            )
        )
    return CatalogReport(tuple(rows), getattr(llm, "_model", None) if llm is not None else None)


def format_report(report: CatalogReport) -> str:
    """One metrics table, then one row per missed question."""
    metrics = []
    gaps = []
    for row in report.systems:
        shown = ", ".join(miss.case_id for miss in row.score.misses) or "none"
        metrics.append(
            (
                row.name,
                f"{row.score.exact:.2f}",
                f"{row.score.precision:.2f}",
                f"{row.score.recall:.2f}",
                f"{row.score.f1:.2f}",
                f"{row.ms_per_query:.1f}",
                _money(row.usd_per_1),
                _money(row.usd_per_1000),
                shown,
            )
        )
        for miss in row.score.misses:
            gaps.append((row.name, miss.case_id, _dump(miss.gold), _dump(miss.predicted)))
    parts = [
        _table(
            ("system", "exact", "precision", "recall", "f1", "ms/query", "$/1", "$/1000", "miss"),
            metrics,
        )
    ]
    if gaps:
        parts.append(_table(("system", "id", "gold", "predicted"), gaps))
    parts.append(
        f"$/1 is (tokens_in * {PRICE_IN:.2f} + tokens_out * {PRICE_OUT:.2f}) / 1_000_000 USD, "
        "averaged over the questions. $/1000 is that average times 1000. The keyword row is 0."
    )
    return "\n\n".join(parts)


async def run(
    *,
    llm=None,
    cases_path: Path = CASES,
    out_dir: Path | None = None,
    tag: str | None = None,
    log: Callable[[str], None] = print,
) -> int:
    """Lint, score, print the table, write JSON and `REPORT.search.md`."""
    if not cases_path.is_file():
        log(f"catalog-eval: {cases_path} not found")
        return 1
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    errors = lint(cases)
    if errors:
        for error in errors:
            log(error)
        return 1
    if llm is None:
        log("catalog-eval: no OPENROUTER_API_KEY, model row skipped")
    report = await evaluate(cases, llm, log=log)
    text = format_report(report)
    log(text)
    directory = out_dir or (RUNS / (tag or _stamp()))
    directory.mkdir(parents=True, exist_ok=True)
    dest = directory / "catalog-search.json"
    dest.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")
    report_text = f"# Catalog search\n\n{text}\n"
    report_path = directory / _REPORT_NAME
    report_path.write_text(report_text, encoding="utf-8")
    log(f"Log: {dest}")
    log(f"Report: {report_path}")
    return 0


def _norm(raw: Mapping) -> dict[str, float | str]:
    out: dict[str, float | str] = {}
    for name in _KNOWN:
        if name not in raw:
            continue
        value = raw[name]
        if name in _NUMERIC:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            number = float(value)
            if math.isfinite(number):
                out[name] = number
        elif isinstance(value, str) and value.strip():
            out[name] = value.strip().casefold()
    return out


def _f1(precision: float, recall: float) -> float:
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def _table(columns: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
    header = "| " + " | ".join(columns) + " |"
    rule = "| " + " | ".join("---" for _ in columns) + " |"
    body = ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join((header, rule, *body))


def _dump(raw: Mapping) -> str:
    return json.dumps(dict(raw), sort_keys=True, ensure_ascii=False)


def _usd(tokens_in: int, tokens_out: int) -> float:
    return (tokens_in * PRICE_IN + tokens_out * PRICE_OUT) / 1_000_000


def _money(value: float) -> str:
    if value == 0:
        return "0"
    return f"{value:.8f}".rstrip("0").rstrip(".")


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


class _Usage:
    """Counts tokens on the filter model. `search_catalog` still reads the reply."""

    def __init__(self, inner) -> None:
        self.inner = inner
        self.tokens_in = 0
        self.tokens_out = 0

    async def achat(self, messages, specs):
        reply = await self.inner.achat(messages, specs)
        self.tokens_in += int(getattr(reply, "tokens_in", 0) or 0)
        self.tokens_out += int(getattr(reply, "tokens_out", 0) or 0)
        return reply


class _Listings:
    def catalog(self):
        return []


class _Events:
    def append(self, _event) -> None:
        return None
