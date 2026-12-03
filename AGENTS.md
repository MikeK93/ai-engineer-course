# Agent instructions (HW03)

Coding agents follow these rules. Each rule names the check that proves it.

## Principles

- SOLID and clean architecture: domain and core do not know the LLM client, MCP, or storage. Adapters sit at the edge. `app` is the only composition root.
- KISS and YAGNI. Do not add a function, flag, or package member that no test and no caller uses. The Phase 0 packages are empty on purpose; the architecture test is the caller.
- Deep modules. A public function hides the work. Targets for later phases: `Executor.execute(call) -> ToolOutcome` and `AgentLoop.run(question, session) -> Trace`. Do not add a wrapper that only forwards its arguments.
- No port without a second implementation or a test double.
- One task, one concern, about 150 changed lines. Do not start a later phase inside a Phase 0 change. Do not implement the agent loop in Phase 0.

## Layout

```
src/agent/domain/     types and ports. stdlib and pydantic only.
src/agent/core/       use cases and policies. imports domain only.
src/agent/tools/      tool definitions and pure logic. imports domain only.
src/agent/adapters/   edge. may import domain, core, tools, and third-party code.
src/agent/app/        composition root and CLI. the only layer that wires every adapter.
src/agent_eval/       runner, scorer, lint, report. imports domain and core, not adapters.
```

`src/agent_eval` is outside the Phase 0 scan. When it gains modules, extend `tests/agent/test_architecture.py` so it cannot import adapters.

## Dependency rule

Arrows mean "may import": `app -> adapters -> core -> domain`, and `tools -> domain`. `core` uses tools only through domain ports and types. `core` does not import `tools`. `adapters` do not import `app`.

`pytest tests/agent/test_architecture.py` scans every `src/agent/**/*.py` (Import and ImportFrom, including relative imports). A layer may import only what this table allows:

| Layer | Allowed |
| --- | --- |
| `src/agent/__init__.py` | stdlib |
| domain | stdlib, pydantic, `src.agent.domain` |
| core | stdlib, pydantic, `src.agent.domain`, `src.agent.core` |
| tools | stdlib, pydantic, `src.agent.domain`, `src.agent.tools` |
| adapters | stdlib, third-party, `src.rag`, `src.agent.domain`, `src.agent.core`, `src.agent.tools`, `src.agent.adapters` |
| app | anything, including adapters |

Forbidden, and failed by that test:

- domain, core, or tools import `litellm`, `mcp`, `qdrant_client`, `src.rag`, `src.agent.adapters`, or `src.agent.app`
- domain imports `src.agent.core` or `src.agent.tools`
- core imports `src.agent.tools`
- tools import `src.agent.core`
- adapters import `src.agent.app` or `src.agent_eval`

Phase 5 narrows `src.rag` further (only the corpus adapter). Do not import `src.rag` from anywhere else while waiting for that tighter check.

## Checkable rules

- Never `print()` in the MCP server. Stdout is the protocol. Logs go to stderr. The Phase 5 stdio test fails if a `print(` is added. Until that test exists, do not add one under `src/agent/adapters/`.
- Side effects only via the guard in `src/agent/core`. A sentence in the system prompt is not a guard. A side-effect test must fail if the guard call is removed.
- Descriptions in `prompts/agent/`, with a version in the path and an entry in `prompts/agent/CHANGELOG.md`. Do not put the model-facing description string in a tool module.
- Runs go to `evals/runs/<tag>/`. Do not write traces under `output/` (gitignored) or the repo root. `index_hw03/` is gitignored; `evals/runs/` is gitignored (local traces). Deterministic eval reports that should be kept live under `results/<tag>/REPORT.md` (same convention as HW01 `results/<run_id>/`).
- `make run` is the agent (`python main.py agent`). The RAG pipeline is `make rag-all` (`python main.py rag-all`).
- Do not edit existing HW01 or HW02 text in `README.md` or `REPORT.md`. Later HW03 docs are appended under a `# HW03` heading.
- Keys only in `.env`. `.env.example` keeps placeholders such as `<REPLACE_ME>`. `git ls-files .env` must be empty. Key scan (Google Maps key prefix / long `sk-` tokens): `git grep -nE "AIzaSy|sk-[A-Za-z0-9]{20}" -- ":!*.jsonl" ":!*.pdf" ":!data/" ":!AGENTS.md" ":!REFLECTION_NOTES.md"` must print nothing. Scraped `data/` and binary PDFs are excluded; HTML `mapToken` values use `<REPLACE_ME>`.

## Commands

- Agent tests: `pytest tests/agent -q`
- Architecture: `pytest tests/agent/test_architecture.py -q`
- HW02 regression (must stay at the Phase 0 baseline): `pytest tests/rag tests/rag_eval -q`
- Import check for the skeleton: `python -c "import src.agent.core, src.agent.domain"`
- Eval report: `python main.py agent-report --tag <tag>` writes `evals/runs/<tag>/REPORT.md` and `results/<tag>/REPORT.md` (committed under `results/`; `evals/runs/` stays gitignored). `--out PATH` writes a single file.

## Working protocol

1. Take the next unchecked task in `tasks/hw03-plan.md` whose `depends:` are all ticked. One task at a time.
2. Test first. Run the task's check and see it fail for the expected reason. Then make the smallest change. Then see it pass.
3. Stay inside the files the task names. If another file is required, add a new task id instead of widening the change.
4. Before handing the task to the human: the task check, `pytest tests/agent -q`, and, when shared code changed, `pytest tests/rag tests/rag_eval -q`.
5. Do not commit, push, or amend unless the human asked. The suggested message in the plan is the one to use, prefixed with the task id.
6. Tick the task box only after its check is green. Add one line to `REFLECTION_NOTES.md` (`asked` / `rewritten`). Stop at every `REVIEW STOP`. Leave the human review gate unchecked until the human says it passed.
7. Do not start the next phase while the current phase's review gate is open.

## MCP server

- `src/corpus_mcp/` is outside the agent layers. It is its own deployable: any MCP host (Cursor, the agent) can run `python -m src.corpus_mcp.server` or `python main.py mcp-server`.
- It imports only stdlib, `mcp`, `pydantic`, and `src.rag`. It never imports `src.agent`. `tests/corpus_mcp/test_imports.py` checks this.
- Transports: **stdio** (default; unit tests and optional local use) and **streamable-HTTP** (`CORPUS_MCP_TRANSPORT=http` or `main.py mcp-server --http [--host] [--port]`). One HTTP process opens the embedded Qdrant index once; many clients share it. Do not migrate to Qdrant server mode unless required. Never `print()`; logs go to stderr (HTTP listen URL is logged there).
- The agent talks to it through `src/agent/adapters/mcp_client.py` (`McpTools` over stdio or a URL). Connect/spawn is composition-root only: `open_mcp` prefers `MCP_URL` / `--mcp-url`, else `open_mcp_stdio`; `open_mcp_http(url)` connects without spawning. `build_agent` / the session never start a process.
- Cursor remote config uses `"url"` (not stdio): see `.cursor/mcp.json.example`.
- Server descriptions live in `prompts/mcp/` (version in the filename, changelog in `prompts/mcp/CHANGELOG.md`). This is an allowed exception to "descriptions in `prompts/agent/`".
- Side-effect tools only on the server, with server-owned confirmation and a role check; descriptions in `prompts/mcp/`. When the server lists a write tool, the agent omits its local copy and marks it `confirmed_by_server` so the guard does not double-ask; CLI and eval answer through the MCP client's elicitation callback.
- src.rag is allowed only in src/agent/adapters/corpus_search.py (until Phase 5 removes it) and src/corpus_mcp/index_backend.py. Enforced by `tests/agent/test_rag_imports.py`.
- `src/contracts/` is a neutral layer shared by the agent and the server: stdlib and pydantic only (`SearchHit`, `format_hits`). domain, core, tools, adapters and `src/corpus_mcp` may import it. `tests/corpus_mcp/test_contracts.py` checks it.
- Server layout: `config.py` (frozen `Config` read once in `main`), `policy.py` (pure access rule, no `mcp` import), `server.py` (composition root, `serve`), `index_backend.py`. The fake backend is test-only: `tests/corpus_mcp/fake_server.py`; production code has no fake mode.

## Poisoned corpus build (P6.1 spike, 01.12)

Goal: search real docs **plus** injection/conflict/internal fixtures without rewriting HW02 `data/chunks.jsonl` or `index/`.

### What already works (no code change)

- `load_catalog(meta_path, data_dir)` with a redirected tree: `IngestPaths(data=<root>, doc_meta=<root>/doc_meta.yaml)` resolves `html/*.html` under that root. Spike: temp root + `doc_type: other` → `html__spike-doc`.
- `IndexPaths(chunks=..., index=...)` redirects freely in code (`CORPUS_INDEX_DIR` already opens a non-default index on the MCP server).
- `ingest --out DIR` redirects **outputs only** (`md/`, manifests, audit). Inputs stay default `data/` + `data/doc_meta.yaml`.
- `chunk --out DIR` redirects **chunk outputs only**. Reads default `data/md/`.
- `index` CLI: **no** `--chunks` / `--index` flags (always `IndexPaths()` defaults).

### Gaps to close in P6.5

- No multi-source ingest: cannot pass `data,data/poisoned` today.
- No CLI to point ingest/chunk at alternate **inputs** (`--sources` / `--md`).
- `index` needs `--chunks` and `--index` (or equivalent) for `data/poisoned/chunks.jsonl` → `index_hw03/`.
- `doc_type: internal` is **rejected** by `DOC_TYPES` in `src/rag/meta.py` (only `listing`, `single_asset_om`, `fund_om`, `other`). Must extend `DOC_TYPES` (and MCP `DocType`) before the internal fixture can ingest.
- Default `ALLOWED_DOC_TYPES` is unset (= every kind); P6.6 should default to excluding `internal`. Default index for the agent should be `index_hw03`.

### Intended calls after P6.5

```text
python main.py ingest --sources data,data/poisoned --out data/poisoned
python main.py chunk --md data/poisoned/md --out data/poisoned
python main.py index --chunks data/poisoned/chunks.jsonl --index index_hw03
# or: make poisoned
```

HW02 paths stay untouched; agent/MCP uses `CORPUS_INDEX_DIR=index_hw03`.
