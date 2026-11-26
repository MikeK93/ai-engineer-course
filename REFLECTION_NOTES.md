# Reflection notes

Scratch for `REFLECTION.md` (Phase 8). Not the submission.

Copy one line per task. Leave `rewritten` empty until the human changes the diff.

Template:

`ID | asked: … | agent: … | rewritten: … | verified: …`

## Entries

- P0.1 | asked: create branch `hw03` | agent: branched from current `master` HEAD and switched to it | rewritten: | verified: `git branch --show-current` prints `hw03`
- P0.2 | asked: add `mcp>=2.3,<3` and install | agent: import failed first with `ModuleNotFoundError`; pin added to `requirements.txt`; `mcp` 2.3.0 installed into the existing Python 3.11.0 `.venv` (no 3.12 venv) | rewritten: | verified: `python -c "import mcp"` exit 0
- P0.3 | asked: document `AGENT_MODEL` with placeholder keys only | agent: set `AGENT_MODEL=openrouter/openai/gpt-4o-mini` in `.env.example`; existing keys stay `<REPLACE_ME>` | rewritten: | verified: file contains `AGENT_MODEL`; no live key added
- P0.4 | asked: `AGENTS.md` with the architecture rules and the working protocol | agent: wrote checkable rules (dependency table, no `print()` on the MCP server, guard, `prompts/agent/`, `evals/runs/`) | rewritten: | verified: file contains `Dependency rule`
- P0.5 | asked: a reflection scratch file whose template records asked / rewritten | agent: this file | rewritten: | verified: file exists
- P0.6 | asked: track `evals/runs/`, ignore `index_hw03/` | agent: added `evals/runs/.gitkeep` and an `index_hw03/` gitignore rule only | rewritten: | verified: `git check-ignore` (see phase exit)
- P0.7 | asked: harvest lesson checks 11.1–7, 12.1–7, 13.1–6 as named tests grouped by phase | agent: `tests/agent/SPEC.md` (20 checks; lesson 12 check 4 assigned to stretch) | rewritten: | verified: 20 named checks in that file
- P0.8 | asked: record the HW02 baseline of `pytest tests/rag tests/rag_eval -q` | agent: 114 passed, 0 failed (44.39s, Python 3.11.0 `.venv`, after `mcp` install). Re-run after the Phase 0 files: 114 passed in 46.24s | rewritten: | verified: pytest summary `114 passed`
- P0.9 | asked: empty package skeleton per the architecture layout | agent: `import src.agent.core` failed first with `ModuleNotFoundError`. Added the five layer packages, `src/agent/__init__.py` (package root; the task line did not name it), `src/agent_eval/__init__.py`, and `tests/agent/__init__.py`. Docstrings only, no loop | rewritten: | verified: `python -c "import src.agent.core, src.agent.domain"` exit 0
- P0.10 | asked: AST dependency scan plus a self-test on a temp violating file | agent: `tests/agent/test_architecture.py`. Real tree is clean. Temp tree flags `litellm`, `mcp`, `qdrant_client`, `src.rag`, core importing tools, tools importing core, and a relative import of `app` from adapters. A legal pydantic import and an adapter importing `mcp` / `src.rag` are not flagged | rewritten: | verified: `pytest tests/agent/test_architecture.py -q` → 2 passed
- P0 exit | asked: run the phase exit commands | agent: `import mcp` exit 0; `pytest tests/agent -q` 2 passed; HW02 still 114 passed. `git grep` key scan is not clean: 10 `data/html/*.html` files contain `window.mapToken` (`AIza…`); `data/pdfs/gs03_849+N+Bunker+Hill+OM.pdf` is a binary `AIza` hit inside compressed bytes; `risk-management` in the Connave OM text/md matches `sk-` + 10 letters. No new key was added. Corpus left untouched. P0.G left unchecked | rewritten: | verified: see the command results above
