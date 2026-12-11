"""Trace files for one eval run. Public API: `runs_dir`, `trace_path`, `write_trace`,
`append_feedback_case`.

Files go under `evals/runs/<tag>/`, never under `output/`. Accepted form-feedback
candidates append to `evals/feedback_cases.jsonl`.
"""

import json
from pathlib import Path
from typing import Any, Mapping

from src.agent.core.pii_mask import mask_pii
from src.agent.domain.trace import Trace

ROOT = Path(__file__).resolve().parents[3]


def runs_dir(tag: str, root: Path | None = None) -> Path:
    """Create `evals/runs/<tag>` and return it."""
    path = (root or ROOT) / "evals" / "runs" / tag
    path.mkdir(parents=True, exist_ok=True)
    return path


def trace_path(directory: Path, task_id: str, repeat: int) -> Path:
    """`<task>-r<k>.json` inside the run directory. `repeat` starts at 1."""
    return directory / f"{task_id}-r{repeat}.json"


def _mask_tree(value: Any) -> Any:
    # shortcut: second copy of the JSON walk, fold into core when a third writer needs it
    if isinstance(value, str):
        return mask_pii(value)
    if isinstance(value, list):
        return [_mask_tree(item) for item in value]
    if isinstance(value, dict):
        return {key: _mask_tree(item) for key, item in value.items()}
    return value


def write_trace(path: Path, trace: Trace) -> None:
    """Write one trace as JSON. Strings pass through `mask_pii`. The parent directory is created if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = _mask_tree(trace.model_dump(mode="json"))
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def append_feedback_case(path: Path, case: Mapping[str, Any]) -> None:
    """Append one JSON object as a line. Creates the parent directory if needed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(dict(case), ensure_ascii=False) + "\n")
