"""Trace files for one eval run. Public API: `runs_dir`, `trace_path`, `write_trace`.

Files go under `evals/runs/<tag>/`, never under `output/`.
"""

from pathlib import Path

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


def write_trace(path: Path, trace: Trace) -> None:
    """Write one trace as JSON. The parent directory is created if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(trace.model_dump_json(indent=2) + "\n", encoding="utf-8")
