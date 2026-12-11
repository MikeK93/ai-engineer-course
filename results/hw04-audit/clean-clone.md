# P7.5 clean-clone dry run

GitHub Actions **Clean clone** on `hw04` at `84bde11` (`P7.5: run clean-clone on hw04 push`).

https://github.com/MikeK93/ai-engineer-course/actions/runs/48805435506

The runner is a fresh checkout. Gitignored files (`data/poisoned/`, `index/`, `index_hw03/`) were not present. `pip install -r requirements.txt` ran, then the two CI command sets.

| Command | Result | Missing file |
| --- | --- | --- |
| `python -m pytest tests/agent/test_api*.py tests/agent/test_architecture.py -q` | 35 passed in 8.24s | none |
| `python -m pytest tests/rag tests/rag_eval -q` | 129 passed in 5.75s | none |

No command needed a file the clone did not have.
