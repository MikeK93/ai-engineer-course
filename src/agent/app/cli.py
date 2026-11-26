"""Agent commands. Public API: `agent_lint`.

Reads the task file and the chunk ids, then prints lint problems. The linter itself
does not open either file.
"""

import json
from pathlib import Path

from src.agent_eval.lint import lint
from src.agent_eval.task_schema import load_tasks

ROOT = Path(__file__).resolve().parents[3]
TASKS = ROOT / "evals" / "agent_tasks.json"
CHUNKS = ROOT / "data" / "chunks.jsonl"


def agent_lint(tasks_path: Path = TASKS, chunks_path: Path = CHUNKS) -> int:
    """Print `N problem(s)`. Returns 0 when the task set is clean."""
    tasks = [task.model_dump() for task in load_tasks(tasks_path)]
    problems = lint(tasks, _chunk_ids(chunks_path))
    for problem in problems:
        print(problem)
    print(f"{len(problems)} problem(s)")
    return 0 if not problems else 1


def _chunk_ids(path: Path) -> set[str]:
    ids: set[str] = set()
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                ids.add(json.loads(line)["chunk_id"])
    return ids
