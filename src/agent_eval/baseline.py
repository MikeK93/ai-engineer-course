"""Committed agent-eval baseline from an explicit run directory's `summary.json`.

Public API: `from_summary`, `write_baseline`, `main`.
Default out path: `evals/agent-eval.baseline.json` (committed; `evals/runs/` stays gitignored).

Shape is metadata plus the full normalized summary (avoids duplicating metrics at the
top level, which would drift from `summary`):

  {
    "tag": "...",
    "generated_from": "evals/runs/<tag>/summary.json",
    "model": "...",              # optional; CLI / write_baseline only
    "trace_count": N,            # optional; counted from *-r*.json
    "predicted_pass_at_1": 0.65, # optional; CLI only
    "summary": { ... }           # entire summary.json, deterministically normalized
  }

`summary` keeps whatever the source file has, including nested per-repeat `runs`
aggregates (not full traces). On a typical first-run summary that is a few KB.

Requires an explicit `--from` run dir. Does not pick a tag or the latest run.

Example:
  python main.py agent-baseline --from evals/runs/first
  python -m src.agent_eval.baseline --from evals/runs/first --out evals/agent-eval.baseline.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
BASELINE_PATH = ROOT / "evals" / "agent-eval.baseline.json"

_SORT_LIST_KEYS = frozenset({"failed", "flaky"})


def _normalize(value: Any, *, key: str | None = None) -> Any:
    """Deterministic JSON-shaped value: sorted mapping keys; sorted failed/flaky lists."""
    if isinstance(value, dict):
        return {k: _normalize(v, key=k) for k, v in sorted(value.items())}
    if isinstance(value, list):
        items = [_normalize(item) for item in value]
        if key in _SORT_LIST_KEYS:
            return sorted(str(item) for item in items)
        return items
    return value


def from_summary(
    summary: dict,
    *,
    generated_from: str,
    trace_count: int | None = None,
    model: str | None = None,
    predicted_pass_at_1: float | None = None,
) -> dict:
    """Build a deterministic baseline: metadata + full normalized `summary`.

    Lists `failed` / `flaky` (at any nesting) are sorted; all mapping keys are sorted.
    Nested `runs` from summary.json are kept in order (per-repeat aggregates).
    """
    out: dict = {
        "tag": summary.get("tag"),
        "generated_from": generated_from,
    }
    if model is not None:
        out["model"] = model
    elif summary.get("model") is not None:
        out["model"] = summary["model"]
    if trace_count is not None:
        out["trace_count"] = trace_count
    elif "trace_count" in summary:
        out["trace_count"] = summary["trace_count"]
    out["summary"] = _normalize(summary)
    if predicted_pass_at_1 is not None:
        out["predicted_pass_at_1"] = predicted_pass_at_1
    return out


def write_baseline(
    run_dir: Path,
    *,
    out: Path | None = None,
    root: Path | None = None,
    model: str | None = None,
    predicted_pass_at_1: float | None = None,
) -> dict:
    """Write baseline JSON from `run_dir/summary.json` to `out`.

    `run_dir` must be supplied by the caller (CLI `--from`). Counts `*-r*.json`
    for `trace_count` when those files exist. Model and predicted pass@1 are
    only written when passed explicitly (or already present on the summary).
    """
    base = ROOT if root is None else root
    target = out if out is not None else base / "evals" / "agent-eval.baseline.json"
    run_dir = Path(run_dir)
    if not run_dir.is_dir():
        raise FileNotFoundError(f"missing run dir: {run_dir}")
    summary_path = run_dir / "summary.json"
    if not summary_path.is_file():
        raise FileNotFoundError(f"missing summary.json: {summary_path}")
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    try:
        generated_from = summary_path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        generated_from = summary_path.as_posix()
    traces = sorted(run_dir.glob("*-r*.json"))
    baseline = from_summary(
        summary,
        generated_from=generated_from,
        trace_count=len(traces) if traces else None,
        model=model,
        predicted_pass_at_1=predicted_pass_at_1,
    )
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(baseline, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    return baseline


def main(argv: list[str] | None = None) -> int:
    """CLI: `--from DIR` writes baseline JSON; `--out` overrides the default path."""
    args = _parse(argv)
    run_dir = Path(args.from_dir)
    out = Path(args.out) if args.out else BASELINE_PATH
    try:
        baseline = write_baseline(
            run_dir,
            out=out,
            model=args.model,
            predicted_pass_at_1=args.predicted_pass_at_1,
        )
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 2
    summary = baseline.get("summary") or {}
    print(f"wrote: {out}", file=sys.stderr)
    print(
        f"tag={baseline.get('tag')} pass_at_1={summary.get('pass_at_1')}",
        file=sys.stderr,
    )
    return 0


def _parse(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=(
            "Write evals/agent-eval.baseline.json from an explicit run directory "
            "(full summary.json under `summary` + metadata). Does not auto-pick a run."
        )
    )
    p.add_argument(
        "--from",
        dest="from_dir",
        required=True,
        help="run directory containing summary.json (e.g. evals/runs/first)",
    )
    p.add_argument(
        "--out",
        default=str(BASELINE_PATH),
        help="output JSON path (default: evals/agent-eval.baseline.json)",
    )
    p.add_argument(
        "--model",
        default=None,
        help="optional model id to record (not read from the environment)",
    )
    p.add_argument(
        "--predicted-pass-at-1",
        type=float,
        default=None,
        help="optional predicted pass@1 to record beside the measured value",
    )
    return p.parse_args(argv)


if __name__ == "__main__":
    raise SystemExit(main())
