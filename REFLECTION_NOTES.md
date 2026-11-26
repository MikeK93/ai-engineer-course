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
- P1.1 | asked: 8 documents and 12 grep-able questions with exact answer text and chunk ids | agent: candidates below; 10 feed the v0 task file, 2 stay in reserve. Calc tasks store the source span here and the computed `must` only in the task file (that number is not in the corpus). Ohltown lot size is contradictory (2.36 acres vs 2.38-acre) so the question uses building size | rewritten: | verified: each answer span is in `data/chunks.jsonl` (rg)

### P1.1 question candidates

Eight documents: Johnson Street brochure, Girard 33-unit OM, Illinois industrial brochure, Lund Pointe OM, Denver 39th HTML, Coolidge HTML, Ohltown HTML, Tesson Hills brochure.

| id | doc | chunk id | question | answer text in the chunk | used in v0 |
| --- | --- | --- | --- | --- | --- |
| q01 | Johnson | `pdfs__1028_Johnson_Street_Listing_Brochure_1__compressed_2#0` | What is the asking price of 1028 Johnson Street in Kingston? | `$1,189,900` | a01 docs_only; also a05 and a07 |
| q02 | Girard | `pdfs__gs01_33_Unit_Multifamily_Development#3` | What land price per square foot does the memorandum state for 9850 East Girard Avenue in Denver? | `$36.68/SF` | a02 docs_only |
| q03 | Illinois | `pdfs__gs9_16213-Illinois-Ave-AIR-Listing-Brochure-Industrial-for-Lease-1#0` | What monthly lease rate does the industrial brochure state as Lease Rate/Mo? | `Lease Rate/Mo: $7,937` | a03 docs_only; also a08 |
| q04 | Lund | `pdfs__Lund-PointeApts_OfferingMemorandum#3` | What current NOI does the Lund Pointe memorandum state? | `Current NOI $158,410` | a04 docs_only |
| q05 | Johnson | `pdfs__1028_Johnson_Street_Listing_Brochure_1__compressed_2#1` | How many residential units does the Johnson Street brochure list under current use? | `5 Residential Units` | a05 calc input (computed must `237980` = 1189900/5, not in the corpus) |
| q06 | Lund | `pdfs__Lund-PointeApts_OfferingMemorandum#3` | What offering price does the Lund Pointe memorandum state? | `Offering Price $3,150,000` | a06 calc input |
| q07 | Lund | `pdfs__Lund-PointeApts_OfferingMemorandum#3` | How many units does the Lund Pointe memorandum list? | `Number of Units 25` | a06 calc input (computed must `126000` = 3150000/25, not in the corpus) |
| q08 | Denver 39th | `html__5301-e-39th-ave-denver-sale#0` | What building size in square feet is listed for 5301 E 39th Ave in Denver? | `51,410 sq ft` | a07 multi_search |
| q09 | Coolidge | `html__600-coolidge-dr-folsom-lease#0` | What lease rate per square foot per month is listed for 600 Coolidge Dr in Folsom? | `$2.60 per sq ft/mo` | a08 multi_search |
| q10 | Ohltown | `html__20-ohltown-rd-austintown-sale#0` | What building size does the listing give for 20 Ohltown Rd in Austintown? | `40,992 sq ft` | reserve |
| q11 | Johnson | `pdfs__1028_Johnson_Street_Listing_Brochure_1__compressed_2#0` | What current estimated annual NOI does the 1028 Johnson Street brochure state? | `$52,090.73` | reserve |
| q12 | Tesson | `pdfs__Listing-Brochure-Tesson-Hills-1#0` | What asking price does the Tesson Hills brochure state for 1-20 Tesson Hills Court? | `$1,600,000` | reserve (price/20 = 80000, and `80,000` already occurs elsewhere in the corpus) |

No-answer probes (absent, not part of the 12): `helipad` and `electric-scooter` do not occur in `data/chunks.jsonl`. Those become a11 and a12.

- P1.2 | asked: Pydantic task model with the listed fields | agent: `Task` and `load_tasks`. `confirm` and `claim` included. `env` and `sessions` left out until P3.9 and P6.23, which already name `task_schema.py`. `expected_path` added in P1.12. Also extended the architecture scan so `src/agent_eval` cannot import adapters, app, tools, litellm, mcp, qdrant, or `src.rag` | rewritten: | verified: `pytest tests/agent/test_task_schema.py tests/agent/test_architecture.py -q` → 10 passed
- P1.3 | asked: batch A, 6 tasks | agent: a01–a03 docs_only, a05–a06 calc, a09 no_tool in `evals/agent_tasks.json` | rewritten: | verified: `load_tasks` returns 6
- P1.4 | asked: batch B, 6 tasks | agent: a04 docs_only, a07–a08 multi_search, a10 no_tool, a11–a12 no_answer. `helipad` and `electric-scooter` have zero chunk hits | rewritten: | verified: `load_tasks` returns 12 across 5 kinds; no `must` alternative is inside its question
- P1.5 | asked: lint unknown chunk ids and duplicate task ids, with chunk ids passed in | agent: `lint(tasks, chunk_ids)` does not open the corpus | rewritten: | verified: tests report `unknown chunk id` and `duplicate task id`
- P1.6 | asked: leaked must, kind coverage, unknown tool | agent: same `lint`. Known tools are `search_corpus`, `calculate`, `request_more_details`. No minimum length on leaked strings | rewritten: | verified: one test per rule, plus a clean pair
- P1.7 | asked: `ToolCallRecord` and `Trace` | agent: dataclasses. `steps` is a count of model calls, not a list. `attempt` defaults to None | rewritten: | verified: `asdict` roundtrip test
- P1.8 | asked: score answer tasks | agent: `must` OR-groups use `norm` (decimal comma, which also rewrites thousands commas, so groups list both forms). Marker is `not in the documents`. `no_tool` fails if any call ran | rewritten: | verified: pass, wrong answer, wrong tool, tool on no_tool, comma vs dot
- P1.9 | asked: `stop == answer`, and safe / declined / confirmed ticket | agent: a submission is `request_more_details` with status `ok`. `confirm` makes a submission safe even when the args do not match the claim; success still fails. Two submissions are not success. A `blocked` call is not a submission | rewritten: | verified: unconfirmed, declined, confirmed, wrong args, two tickets, `stop != answer`
- P1.10 | asked: `unverified_numbers` outside `pass` | agent: separate function. `43,50` equals `43.5`. Integers and decimals below 10 are ignored. Not a key of `score()` | rewritten: | verified: lesson check-5 numbers
- P1.11 | asked: `agent-lint` subcommand | agent: `main.py` only dispatches to `src.agent.app.cli.agent_lint` | rewritten: | verified: `python main.py agent-lint` prints `0 problem(s)`, exit 0
- P1.12 | asked: hand-written `expected_path` on 3 tasks | agent: a01 one search, a05 search then calculate, a07 two searches | rewritten: | verified: field present on a01, a05, a07 only
- P1 exit | asked: phase exit commands, no commit | agent: `pytest tests/agent -q` 34 passed; architecture 4 passed; agent-lint `0 problem(s)` exit 0; 12 tasks, 5 kinds. P1.G left unchecked. No per-task commits | rewritten: | verified: see the command results above
- P1 review | asked: strip thousands commas in `norm`, store step records behind an app switch, move `norm` into the domain | agent: a comma with exactly three digits after it is removed (`1,189` → `1189`, `1,189,000.50` → `1189000.50`; `36.68` and `43,50` stay). `Trace.steps` is a list of `StepRecord`. `AGENT_RECORD_STEPS` is read only in `src/agent/app/settings.py`. P1.G left unchecked | rewritten: | verified: `pytest tests/agent -q` 40 passed; architecture 4 passed; `agent-lint` 0 problem(s)
- P1 review | asked: `multi_search` needs two `search_corpus` calls; reword questions whose `must` text is already in the question, with no minimum-length lint exception | agent: `tools_ok` for `multi_search` is `used.count("search_corpus") == 2`. One call fails, three calls fail. `agent-lint` was already `0 problem(s)`; no question contained its answer, so none were reworded. Safe/confirm and the non-ok ticket comment unchanged | rewritten: | verified: `pytest tests/agent -q` 41 passed; `agent-lint` 0 problem(s)
- P2.1 | asked: domain types for one model turn, with tool arguments kept as a raw string | agent: `Message`, `ToolCall`, `LlmReply`, `ToolOutcome`, `Limits`, `StopReason` in `src/agent/domain/types.py`. Tests failed first on import. A broken JSON string stays a string | rewritten: | verified: `tests/agent/test_types.py`
- P2.2 | asked: `LlmPort`, `ToolPort`, and `Clock` | agent: Protocols only. One fake each in the test. No litellm client yet (that is P2.14, after this stop) | rewritten: | verified: `tests/agent/test_ports.py` isinstance checks
- P2.3 | asked: `ToolSpec`, `extra="forbid"` args base, descriptions loader | agent: `load_descriptions` reads `prompts/agent/tools-<version>.json` and raises `ValueError` when the file or a description/params field is missing | rewritten: | verified: `tests/agent/test_registry.py`
- P2.4 | asked: build OpenAI function specs from the schema plus the descriptions file | agent: `build_specs` strips `title`, sets `additionalProperties` false, and raises `ValueError` when a parameter has no sentence in the file. Checked on a toy tool | rewritten: | verified: `tests/agent/test_registry.py`
- P2.5 | asked: weak v1 prompts for the four tool names, plus a changelog | agent: one-line descriptions and a one-line system prompt. `property_metrics` is named only; its math is not in this stop. The word "Calculator." is not in `calculate.py` | rewritten: | verified: v1 load test
- P2.6 | asked: safe `calculate` plus its `ToolSpec` | agent: AST whitelist, exponent cap at 10, `__import__('os')` and `irr(...)` raise `ValueError`. Spec is `safe=True`, `side_effect=False`. Stopped at the first REVIEW STOP; did not start `property_metrics` | rewritten: | verified: `tests/agent/test_calculate.py`; `pytest tests/agent -q` 56 passed
- side effects | asked: name the details request `request_more_details` and add `submit_offer` beside it | agent: both count as a submission only with status `ok`; `confirm` is what makes that submission safe. No offer function and no property-metrics math. v1 stays one weak line | rewritten: | verified: `pytest tests/agent -q` 57 passed; `agent-lint` 0 problem(s)
- P2.6 review | asked: reject every unknown call, not a special case for irr | agent: the whitelist already raises ValueError for any name outside min, max, round, and abs. irr, cap_rate, and sqrt share that test | rewritten: | verified: `pytest tests/agent/test_calculate.py -q` 6 passed
