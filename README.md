# Structured Extraction Service

Extracts structured data (see `src/schema.py`) from commercial real estate PDFs, compares models and prompt versions, and scores them against a golden set.

## Requirements

- Python 3.11+
- An API key for one provider supported by [LiteLLM](https://docs.litellm.ai/docs/providers) (Gemini, OpenAI, Anthropic, OpenRouter, ...)
- [Ollama](https://ollama.com) for the local model

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env      # then fill in the key
ollama pull qwen2.5:3b      # local model
ollama list                 # check Ollama is running before local runs
```

`.env` variables:

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY` / `OPENROUTER_API_KEY` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` | Key for the provider you use |
| `EXTRACT_MODEL` | Default API model as a LiteLLM string, e.g. `gemini/gemini-2.5-flash`, `openai/gpt-4o-mini`, `openrouter/google/gemini-2.5-flash`. `run` uses only this |
| `EXTRA_EXTRACT_MODELS` | Optional comma-separated LiteLLM strings. `grid` runs `EXTRACT_MODEL`, then each of these, as its own results folder |
| `LOCAL_MODEL` | Local model, e.g. `ollama_chat/qwen2.5:3b` |
| `OLLAMA_API_BASE` | Ollama URL, default `http://localhost:11434` |

Switching provider means changing `EXTRACT_MODEL` and the matching key. No code changes.

## Workflow

```powershell
# 1. (optional) extract and cache text from all PDFs into data/texts/
python main.py extract

# 2. run a config on the golden set (10 documents) or on everything; the run is scored automatically
python main.py run --config configs/api_t0.yaml --golden
python main.py run --config configs/local_t0.yaml --golden
python main.py run --config configs/api_t0.yaml          # all 30 documents

# 3. (optional) re-score a run, e.g. after changing the scoring rules
python main.py eval results/<run_id>

# 4. run the whole comparison: every config in configs/ x prompt versions, on the golden set
python main.py grid --prompts v1 v2

#    or pick the config, prompt version and golden set version explicitly
#    (each config x prompt creates its own results/<run_id>/ and is scored)
python main.py grid --configs configs/api_t0.yaml --prompts v3 --golden-version v2 --input pdf

# 5. aggregate all scored runs into REPORT.md
python main.py report --all
```

Then fill in the error analysis and production choice in `REPORT.md`. `report --all` only rewrites the table between the `AUTO` markers.

Every run creates `results/<run_id>/` with:

| File | Content |
|---|---|
| `config.json` | Resolved config (model, prompt version, sampling, limits) |
| `<document>.json` | Output, status, repair flag, latency, tokens, cost |
| `run.jsonl` | One log line per document (model, prompt version, sampling, status) |
| `metrics.json`, `report.md` | Created by `eval`: accuracy, validity, latency, cost, top errors |

## Commands

| Command | Options | Description |
|---|---|---|
| `python main.py extract` | | Extract text from every PDF in `data/pdfs/` and cache it in `data/texts/` |
| `python main.py run` | `--config FILE` (required), `--golden`, `--limit N`, `--golden-version V`, `--input text|pdf` | Extract structured data for the documents, then score the run if it contains golden documents. `--golden` restricts to the golden-set documents, `--limit` to the first N. `--input text|pdf` overrides the config's `input_mode` and appends it to the run name |
| `python main.py eval RUN_DIR` | `--golden-version V` (`v1` = `golden.json`, otherwise `golden_V.json`) | Score a run against `data/golden.json` (or `golden_V.json` with `--golden-version V`) and write `metrics.json` and `report.md` into the run folder |
| `python main.py grid` | `--configs FILE...`, `--prompts V...`, `--all`, `--limit N`, `--golden-version V`, `--input text|pdf` | Run several configs on the golden set and score each; each config x model x prompt creates its own `results/<run_id>/`. Default is every file in `configs/`. A config with `model_env: EXTRACT_MODEL` runs `EXTRACT_MODEL` plus each model in `EXTRA_EXTRACT_MODELS`. With only the default model, the run name is unchanged; with extras, each model adds a short suffix. `--prompts v1 v2` overrides the config's prompt version and repeats each config per prompt version. `--golden-version V` picks the golden set (`v1` = `golden.json`, otherwise `golden_V.json`). `--input text|pdf` overrides each config's `input_mode` and appends it to the run name. `--all` uses all documents |
| `python main.py report --all` | | Aggregate every scored run in `results/` into the table in `REPORT.md`; hand-written sections are kept |

## Configs (`configs/*.yaml`)

| Key | Meaning |
|---|---|
| `name` | Run label, used in the run folder name |
| `model_env` | Env var that holds the model string (`EXTRACT_MODEL` or `LOCAL_MODEL`) |
| `input_mode` | `text` (extract text from the PDF) or `pdf` (send the raw PDF; API models only) |
| `prompt_version` | File in `prompts/` without extension, e.g. `v1` |
| `sampling.temperature`, `sampling.top_p` | Sampling parameters |
| `max_pages`, `max_tokens` | Truncation. `text` mode applies both, `pdf` mode only `max_pages` |
| `timeout`, `max_retries` | Per-call timeout (seconds) and retry count |
| `extra_params` | Passed to the provider, e.g. `num_ctx: 8192` for Ollama |

To compare sampling settings, copy a config and change `name` and `sampling`. Included: `*_t0` (temperature 0, top_p 1.0) and `*_t07` (temperature 0.7, top_p 0.9) for the API and local model.

`input_mode: pdf` sends the raw PDF and works only with API models that accept PDFs (Gemini, OpenAI, Anthropic). It is not supported for Ollama.

## How processing works

1. The document is loaded in `text` or `pdf` mode and truncated per config.
2. The prompt from `prompts/<version>.md` is sent with structured output enforced by the schema.
3. The response is validated against the schema. If invalid, one repair attempt sends the invalid output and the validation error back to the model.
4. If it is still invalid, the record is marked `failed`.

## Metrics

- **Field accuracy:** per field and overall, against the golden set. Strings are compared case-insensitively, numbers within 1%, lists as sets. Failed records count as wrong.
- **Valid %:** responses valid against the schema, overall and on the first try.
- **Latency:** p50 and p95 in seconds, including the repair call.
- **Cost:** per 1000 documents, from LiteLLM pricing. Local models cost $0.

## Prompts

Prompts live in `prompts/<version>.md` with front-matter. `prompts/CHANGELOG.md` explains what changed in each version and why.

To add a version: create `prompts/v3.md` with `version` and `date` front-matter, add a changelog entry (what changed, why), and use it with `grid --prompts v3` or `prompt_version: v3` in a config.

## Submission notes

- Commit `.env.example`, never `.env`.
- Commit `data/`, `prompts/`, `results/` and `REPORT.md`.

## Layout

```
main.py            CLI
src/               schema, config, documents, llm, pipeline, evaluate
configs/           run configs
prompts/           prompt versions and changelog
data/pdfs/         source documents
data/texts/        cached extracted text
data/golden.json   golden set (gs* documents)
results/           run outputs and reports
```

---

# RAG pipeline

Second slice of the same project: the same documents, indexed as chunks and answered with citations. The plan, decisions and phase checklist are in [`tasks/hw02-plan.md`](tasks/hw02-plan.md).

```
data/pdfs + data/html -> ingest -> data/md -> chunk -> data/chunks.jsonl -> index (Qdrant + BM25)
   -> search (hybrid, rerank) -> answer with citations or "not in the documents" -> evals in CI
```

**Status:** The pipeline is implemented through Phase 8: ingest, chunk, index, answer, eval, gate, and CI. One command runs it: `python main.py rag-all` (also `make rag-all`). `make run` is the agent (`python main.py agent`). `make extract` remains the block-1 extraction recipe.

## Extra setup

```powershell
pip install -r requirements.txt        # now also: pymupdf4llm, sentence-transformers, qdrant-client, rank-bm25, ...
pip install -r requirements-ocr.txt    # optional, only for the `ocr` command (Docling, large)
```

`pip install` pulls in PyTorch through `sentence-transformers`, so the first install is large. `python main.py --help` works without it.

Optional `.env` variables (defaults shown in `.env.example`):

| Variable | Purpose | Default |
|---|---|---|
| `RAG_MODEL` | LiteLLM string for answers (uses `GEMINI_API_KEY`) | `gemini/gemini-2.5-flash` |
| `JUDGE_MODEL` | LiteLLM string for the eval judge (uses `OPENROUTER_API_KEY`) | `openrouter/openai/gpt-4o-mini` |
| `EMBED_MODEL` | Local embedding model | `BAAI/bge-small-en-v1.5` |
| `RERANK_MODEL` | Local cross-encoder | `cross-encoder/ms-marco-MiniLM-L-6-v2` |
| `ANSWER_CACHE_TTL_MINUTES` | How long a semantic answer-cache row stays valid | `1440` (1 day) |

## RAG commands

| Command | Phase | Status |
|---|---|---|
| `python main.py ingest [--full] [--workers N]` | 2 | implemented |
| `python main.py ocr [--only TEXT...] [--limit N]` | 3 | implemented (needs `pip install -r requirements-ocr.txt`) |
| `python main.py chunk [--only TEXT...] [--out DIR]` | 4 | implemented |
| `python main.py chunk-compare` | 4 | implemented |
| `python main.py index` | 5 | implemented (first run embeds on CPU, about 30 min; later runs reuse `.cache/embeddings.sqlite`) |
| `python main.py search "<query>" --config vector\|bm25\|hybrid\|rerank [-k N] [--doc-type T...] [--as-of-min YYYY] [--include-boilerplate] [--include-skip]` | 5 | implemented |
| `python main.py ask "<question>" --config vector\|bm25\|hybrid\|rerank [-k N] [--doc-type T...] [--as-of-min YYYY] [--include-boilerplate] [--include-skip] [--log PATH]` | 6 | implemented (default config `rerank`; writes `output/answers-<timestamp>.jsonl`; reuses `.cache/answers.sqlite` when the question is close and the packed sources match) |
| `python main.py lint-testset` | 7 | implemented |
| `python main.py eval-retrieval [-k N]` | 7 | implemented (vector, bm25, hybrid, rerank on answerable cases; writes `output/retrieval-<timestamp>.json`) |
| `python main.py rag-eval [--repeat N] [-k N]` | 7 | implemented (answers the test set, scores, judges, writes `output/report-<prompt>-<timestamp>.md`; same answer cache as `ask`, local only — CI does not restore it) |
| `python main.py calibrate [--eval FILE]` | 7 | implemented (re-judges the 15 labeled answers; writes `output/calibration-judge-v1-<timestamp>.json`) |
| `python main.py save-baseline [--eval FILE]` | 7 | implemented (writes `evals/baseline.json` and `evals/baseline.source-metadata.json` from a `rag-eval --repeat 3` JSON) |
| `python main.py k-sweep` | 7 | implemented (k=3, 5, 10; writes `RAG_REPORT.md`) |
| `python main.py aggregate-reports` | 7 | implemented (one row per `output/report-v*.md` in `RAG_REPORT.md`) |
| `python main.py rag-all` | 8 | implemented (ingest, chunk, index, retrieval eval, answer eval; skips OCR and unchanged chunk or index inputs). `make rag-all` calls it |

`rag-eval` is not called `eval` because `python main.py eval RUN_DIR` already scores block-1 extraction runs.

## Cost per 1000 questions

Cost per 1000 questions is the k-sweep table in [`RAG_REPORT.md`](RAG_REPORT.md). That sweep uses prompt v2 and rerank, with a context budget of 8000 tokens, at k = 3, 5 and 10. Answer cost is $1.20, $1.63 and $2.29 per 1000 questions. Judge cost is $0.19, $0.22 and $0.24 per 1000 questions. k=5 is the current default.

## Chunking

Production chunking is by heading. `chunk` cuts each document on its headings. Fixed 400/80 windows remain a baseline in `measurements/chunking/`. `python main.py chunk-compare` measures them on the documents listed in `measurements/chunking/targets.yaml`. Sizes use the bge tokenizer.

On these four documents, heading chunks have no mid-sentence starts and no cut table rows. Every chunk has a section for citations, and `embed_prefix` (title and section) gives numbers context. Tables carry the answers; cutting a row separates a number from its label. Heading chunks are smaller than the fixed windows, and 30 to 40 percent more numerous. The decision is recorded in [`RAG_CHANGELOG.md`](RAG_CHANGELOG.md).

| Document | Strategy | Chunks | Avg tokens | Max | Mid-sentence starts | Cut table rows | Empty section |
|---|---|---|---|---|---|---|---|
| gs01 | by heading | 19 | 177 | 394 | 0 | 0 | 0 |
| gs01 | fixed 400/80 | 10 | 382 | 400 | 1 | 4 | 10 |
| gs9 | by heading | 4 | 227 | 394 | 0 | 0 | 0 |
| gs9 | fixed 400/80 | 3 | 350 | 400 | 1 | 0 | 3 |
| Retreat at Arcway | by heading | 80 | 267 | 477 | 0 | 0 | 0 |
| Retreat at Arcway | fixed 400/80 | 61 | 398 | 400 | 23 | 35 | 61 |
| Centurion p1-40 | by heading | 137 | 236 | 479 | 0 | 0 | 0 |
| Centurion p1-40 | fixed 400/80 | 98 | 398 | 400 | 49 | 28 | 98 |

## Known limits

Photo-only pages need OCR. A page under 50 characters with an image is marked `ocr_required`, and the same flag covers a page drawn as outlines (more than 20 vector paths and no text layer). `python main.py ocr` reads those pages with Docling. CI does not run OCR.

Some tables are over-detected when a PDF is converted to Markdown.

Follow-up rewrite is not implemented. It is a future extension. Each question is answered on its own.

## RAG layout

```
src/rag/             ingest, chunk, index, retrieve, answer (config.py has paths and constants)
src/rag_eval/        test-set lint, scoring, judge, gate
measurements/chunking/   chunk-compare only: fixed-window baseline, targets.yaml
data/doc_meta.yaml   one entry per raw file: title, doc_type, as_of, source_url, versions
data/html/           saved listing pages
data/md/             Markdown per document version (generated)
data/ocr/            OCR output for pages with no text layer (generated, committed)
data/chunks.jsonl    chunks with metadata (generated, committed)
prompts/rag/         versioned RAG and judge prompts; history in RAG_CHANGELOG.md
evals/               testset.json, labels.json, baseline.json, baseline.source-metadata.json
index/, .cache/, output/   rebuilt locally, not committed
```

`prompts/rag/` holds versioned answer prompts (`v1` through `v5`) and the judge prompts (`judge-v1`). Their history is [`RAG_CHANGELOG.md`](RAG_CHANGELOG.md). `prompts/rag/` has no `CHANGELOG.md`. `evals/` holds `testset.json`, `labels.json`, `baseline.json`, and `baseline.source-metadata.json`. `index/`, `.cache/`, and `output/` are rebuilt locally and are not committed.

# Agent / MCP

## Listing Desk — problem (course pitch)

Broker agencies want their own agent on listings they control. Buyers want to search, follow a listing, and confirm the next step in plain English. The system cites the documents or says it does not know, and it waits for a person before it sends an offer.

Course pitch: [`tasks/hw04/pitch-v5.html`](tasks/hw04/pitch-v5.html) (about 5 minutes).

Usefulness shows up in metrics already in this repo: agent `pass_at_1` and `safe` / `unsafe_actions` on `make agent-eval` (see tag `final` in [`REPORT.md`](REPORT.md)), plus live `traffic.dont_know_share` on `GET /metrics` for abstains and uncited answers. `python main.py stream-ttft` measures time to first streamed token on a live gateway (not full answer latency). `python main.py catalog-eval` scores catalog filter accuracy and in-process ms/query on the eval cases (not browser round-trip).

**Start:** Copy `.env.example` to `.env` and fill in the placeholders. Run `make poisoned` once so `index_hw03` exists. Then `docker compose up --build` starts Redis, MCP (internal port 8080, not published), the API on port 8000, the worker, and the website at http://localhost:5173. `make ui` is only the Vite dev server on port 5173 and expects the API already on 8000. The demo session must be Investor. A non-investor ask is HTTP 403.

**Known limits:** PII is masked on the gateway ask, not on the CLI, the session answer, the job body, bench, or feedback. Twenty parallel asks had an e2e p50 of about 60s (60014 ms). The LLM fallback is implemented and has no live run. The semantic cache is off. MCP auth is not wired. `data/chunks.jsonl` is in the public repo. Tag `final` pass@1 is 0.53 (60 of 114; the report prints 0.5263) against a goal of 0.75. A few docs still describe an older run.

**Limits:**

- No buyer budget page;
- API keys have no dedicated screen; spend appears on the admin user page;
- No real auth (SSO or proper registration);
- Lack of time to improve quality of an agent;

Hand-written tool-calling agent over the commercial real-estate corpus, with a shared corpus MCP server (`src/corpus_mcp`). The model calls tools in a loop (`AgentLoop`) until it answers or a limit stops it. With MCP connected, the agent routes every tool the server lists over MCP (`search_corpus`, `calculate`, `property_metrics`, and write tools when enabled) and keeps only unlisted tools local (`remember`, plus ticket/offer when the server does not expose them). Side effects go through a confirmation guard.

Prefer one streamable-HTTP process so Cursor and the agent share the index: `make mcp` (or `python main.py mcp-server --http --port 8080`), then `MCP_URL=http://127.0.0.1:8080/mcp` (or `--mcp-url`) for the agent, and `.cursor/mcp.json` with a `url` field (see `.cursor/mcp.json.example`). The API stays on port **8000**. Compose does not publish MCP. Stdio spawn remains the fallback when `MCP_URL` is unset. Details: [`REPORT.md`](REPORT.md), [`AGENTS.md`](AGENTS.md).

Eval tasks are in `evals/agent_tasks.json`; traces land under `evals/runs/<tag>/`. Agent rules for coding agents are in [`AGENTS.md`](AGENTS.md). Metrics and the first-vs-final comparison are in [`REPORT.md`](REPORT.md).

## Tools

| Tool | Where | Safe? | Role |
| --- | --- | --- | --- |
| `search_corpus` | MCP | yes | Hybrid search over the indexed docs; returns citeable hits |
| `calculate` | MCP | yes | Ordinary arithmetic (products, sums, min/max) |
| `property_metrics` | MCP | yes | Named CRE metrics: NOI, cap rate, cash-on-cash, equity multiple, IRR |
| `request_more_details` | MCP* | no | Open a ticket for a missing fact; needs confirmation |
| `submit_offer` | MCP* | no | Record an offer; needs confirmation |
| `remember` | Local | yes | Store a lasting preference (`focus_property`, `currency_unit`, `answer_style`) |

\*MCP when `ENABLE_WRITE_TOOLS=1`; otherwise Local. Model-facing descriptions live under `prompts/agent/` (system prompt + `tools-vN.json`), not in the tool modules.

## Architecture

```
CLI (main.py agent / agent-eval)
  -> app wiring (build_agent, open_mcp)
       -> AgentLoop + Executor + Guard + Memory
            -> LLM adapter (LiteLLM / OpenRouter)
            -> local tools (remember; ticket/offer only if MCP does not list them)
            -> MCP client -> corpus MCP server (search_corpus, calculate, property_metrics; write tools when enabled)
                 -> Qdrant index (index_hw03) + policy
  -> agent_eval (lint, score, report) reads traces only
```

Layers: `domain` (types/ports) <- `core` (loop, executor, guard, limits) ; `tools` (pure specs/logic) ; `adapters` (LLM, MCP, faults, stores) ; `app` is the only composition root. `src/corpus_mcp` is a separate deployable and does not import `src.agent`.

## Why MCP

The corpus tools are not only for `python main.py agent`. The same server is a second (and third) host: Cursor talks to it over streamable-HTTP (`.cursor/mcp.json` with a `url`), and the test suite / eval runner attach as MCP clients too. One process, one index warm-up, one policy (`src/corpus_mcp/policy.py`), one tool list — instead of re-implementing search and write rules inside each client.

That is the main reason for MCP here. In-process function calling would be enough if the only caller were the CLI agent loop. `remember` stays local for that reason (session preference store, not shared). Spawning a stdio child per agent run still costs a cold embedder load; prefer one HTTP server and `MCP_URL` / `--mcp-url` when Cursor or long evals are in play.

## Run commands

```powershell
# one question (spawns stdio MCP unless MCP_URL / --mcp-url is set)
python main.py agent --ask "What is the asking price for Johnson Creek?"

# interactive REPL (same wiring)
python main.py agent

# shared HTTP MCP, then point the agent at it
python main.py mcp-server --http --port 8080
$env:MCP_URL = "http://127.0.0.1:8080/mcp"
python main.py agent --ask "..."

# eval suite (writes evals/runs/<tag>/)
python main.py agent-eval --tag smoke --only a01 --repeat 1

# inject tool faults for resilience checks (timeout, 503, 429, schema, dupe)
# FAULTS=search_corpus:503 python main.py agent --ask "..."   # POSIX
$env:FAULTS = "search_corpus:503"
python main.py agent --ask "..."

# lint tasks; write REPORT.md from a run tag
python main.py agent-lint
python main.py agent-report --tag final
```

`FAULTS=` is a comma-separated list of fault names or `tool:fault` (example: `FAULTS=search_corpus:503`). Optional `FAULT_FIRST_N` limits how many matching calls fail.

## Memory

Long-term memory is local to the agent (not MCP). Set `AGENT_MEMORY_PATH` to a JSON file (Makefile defaults to `output/agent_memory.json`); without it, memory is process-local and discarded when the process exits.

| Stored | How | Limits |
| --- | --- | --- |
| Facts | `remember` tool: `focus_property`, `currency_unit`, `answer_style` | value ≤ 80 chars; instruction-like / secret text rejected |
| Form rules | REPL `/down <comment>` when the comment is a form preference (length, bullets, language, …) | ≤ 5 rules; content/policy comments rejected |
| Episodes | end-of-session summaries (topics + document ids only, never raw user text) | newest 20 kept |

**Stale data:** on load, facts older than 30 days (`FACT_TTL_SECONDS`) are dropped and the store is rewritten. Invalid facts and rejected feedback strings are purged the same way. Newest fact wins per key; newest feedback rules win when over the cap.

## Feedback (before / after)

In the interactive agent (`python main.py agent` / `make run`), `/up` is a no-op for storage; `/down <comment>` stores an accepted form rule and appends a candidate line to `evals/feedback_cases.jsonl`.

Real thumbs-down from that file (before + feedback):

```text
User> calculate how much it'd take to buy it for the year and how much i need to stash monthly
Agent> To buy the property at a price of $1,189,900 for the year, you would need to stash approximately $118,990.00. If you plan to save monthly, you would need to set aside about $99,158.33 each month.
User> /down use shorter form
```

Source: `evals/feedback_cases.jsonl` (first line).

Eval task `feedback_change` does the same pattern (`/down answer in at most three short sentences`), then asks for Lund Pointe NOI. The scored after-turn answer from `evals/runs/final/feedback_change-r1.json`:

```text
User> What current NOI does the Lund Pointe memorandum state for 3300 Valentine Ln SE?
Agent> The current NOI for 3300 Valentine Ln SE, according to the Lund Pointe memorandum, is $158,410 as of February 16, 2016 (source: Lund Pointe Offering Memorandum, chunk#3).
```

That answer is 170 characters (under the task `max_chars: 320` check).

## Model and cost

Default model: `openrouter/openai/gpt-4o-mini` (`AGENT_MODEL` in `.env`). Token prices used by the agent and the eval aggregator (`src/agent/app/config.py`, `src/agent_eval/aggregate.py`), USD per million tokens:

| Direction | USD / 1M tokens |
| --- | --- |
| input (`PRICE_IN`) | 0.15 |
| output (`PRICE_OUT`) | 0.60 |

Per request (one task run):

```text
usd = (tokens_in * 0.15 + tokens_out * 0.60) / 1_000_000
```

Cost per 1000 requests is the mean of those per-task costs, times 1000. From `evals/runs/final/summary.json` (final eval, `--repeat 3`):

| Metric | Value |
| --- | --- |
| `usd_per_task` | 0.001315690789473684 |
| `usd_per_1000` | 1.315690789473684 |
| mean tokens (in+out accounting in the run) | 8391.035087719298 |

So about **$1.32 per 1000 requests** on that final run.

## Commands

| Target | Runs | Notes |
| --- | --- | --- |
| `make run` | `python main.py agent` | Agent REPL; one-shot with `ASK="…"`. |
| `make rag-all` | `python main.py rag-all` | Ingest → chunk → index → retrieval eval → answer eval. |
| `make extract` | block-1 extraction golden run | Structured extraction recipe (unchanged). |
| `make agent-eval` | `python main.py agent-eval` | Optional `ONLY=`, `REPEAT=`, `TAG=`. |
| `make poisoned` | ingest + chunk + index for `index_hw03` | Does not rewrite `data/chunks.jsonl` or `index/`. |
| `make ui` | `npm run dev` in `web/` | Website only, port 5173. Expects the API already on 8000. |

`make run` is the agent (`python main.py agent`). `make rag-all` is the RAG pipeline.

## Links

| What | Where |
| --- | --- |
| Metrics / first vs final | [`REPORT.md`](REPORT.md) (`# Agent system`), also [`results/final/REPORT.md`](results/final/REPORT.md) |
| First eval run | [`evals/runs/first/`](evals/runs/first/) (`summary.json` + traces; local, gitignored) |
| Final eval run | [`evals/runs/final/`](evals/runs/final/) (`summary.json` + traces; local, gitignored) |
| Eval tasks | [`evals/agent_tasks.json`](evals/agent_tasks.json) |
| Prompt history | [`prompts/agent/CHANGELOG.md`](prompts/agent/CHANGELOG.md) |
| Agent coding rules | [`AGENTS.md`](AGENTS.md) |

# Production

Request logs are appended as JSONL to `log_<UTC timestamp>.json` (name fixed at the first write) and key-budget alerts to `alerts.jsonl`, under `evals/runs/gateway/` or `GATEWAY_LOG_DIR` when that is set.

## Where to look

Same directory: `evals/runs/gateway/`, or `GATEWAY_LOG_DIR` when that is set. `trace --last` reads the newest `log_<UTC timestamp>.json` there.

| Question | Where |
| --- | --- |
| What did this request do? | `log_<UTC timestamp>.json`: stages, tokens, cost, stop |
| Did a key-budget warning fire? | `alerts.jsonl` |
| Show the newest request on one screen | `python main.py trace --last` |
| Are latency, traffic, and errors moving? | `GET /metrics` |
| What did the worker do to this job? | stderr (`job_worker` start / finish, `job` status hops); admin job page `events` |
| Are jobs finishing? | `GET /metrics` `jobs` |

## Golden signals

`GET /metrics` returns four groups. Each request line in `log_<UTC timestamp>.json` repeats them under `golden_signals`.

| Signal | `GET /metrics` | `log_<UTC timestamp>.json` | Alert |
| --- | --- | --- | --- |
| Latency | `latency.e2e_ms_p99` | `golden_signals.latency.e2e_ms` | — |
| Traffic | `traffic.requests`, `traffic.dont_know_share` | `golden_signals.traffic` | — |
| Errors | `errors.provider`, `errors.guard_block`, `errors.rate_limit` | `golden_signals.errors.provider`, `stop` `provider_error` | — |
| Saturation | `saturation.queue_depth`, `saturation.budget_used_usd` | `golden_signals.saturation.budget_used_fraction` | `alerts.jsonl` `alert` = `key_budget_warning` |

`traffic.dont_know_share` is abstains divided by requests. An abstain is stop `abstain`, or an `answer` with no citation.

## Jobs

`python main.py job-worker` logs each attempt on stderr. `job_worker` logs start, a held lock, and finish time. `job` logs each status hop (`pending -> running`). Those hops are saved on the job as `events` (time and status only) and shown on the admin job page. The question and the upload stay off both. `GET /metrics` `jobs` counts each status and reports `duration_ms_p50`, the nearest-rank p50 of the time from `created` to `finished` for `done` and `error`.

## Lethal Trifecta

Private data, untrusted content, and an outbound action are dangerous together.

- Private data is a phone number, an email, or a Ukrainian ІПН in the question, plus session memory.
- Untrusted content is listing text and the poisoned investor-relations notice.
- Outbound actions are `request_more_details` and `submit_offer`.

The breaks are a mask before the model and the trace, a 4xx on the poisoned-notice instruction, wrap plus the injection marker in the table below, and Confirm before a side effect.

### Trace names

| name | check |
| --- | --- |
| `markers` | trace field |
| `untrusted_injection` | injection marker |

## Key budget alert

When daily spend for an API key reaches **80%** of `API_KEY_BUDGET_USD`, each affected request emits one JSON line on logger `agent.alert`:

`{"alert":"key_budget_warning","trace_id":"...","spent_usd":...,"cap_usd":...}`

Tail gateway logs and grep for `key_budget_warning` (or `"alert":"key_budget_warning"` in JSON).

**Who acts:** whoever runs the gateway (course demo operator or integrator watching logs).

**What to do:** raise `API_KEY_BUDGET_USD` for that deployment, revoke the key with `DELETE /api-keys/{key_id}` and issue a new one, or pause traffic until the UTC calendar day rolls over and the Redis `budget:*` counter resets.

## Architecture

Gateway (`src/agent/app/`) sits at the edge. Domain and core stay free of FastAPI, Redis, and `litellm`. Adapters hold Redis, auth, cache, logging, and the LiteLLM client. MCP corpus search is a separate deployable (`src/corpus_mcp/`).

```mermaid
flowchart LR
  Client --> Gateway
  Gateway --> Guardrails
  Guardrails --> Loop
  Loop --> Guard
  Loop --> Tools
  Tools --> MCP
  Tools --> Memory
  Loop --> LLM
  LLM --> Fallback
  Gateway --> Redis
  Gateway --> Trace
```

| Layer | Path | Role |
| --- | --- | --- |
| Gateway | `src/agent/app/api.py`, `http/endpoints/` | Bearer auth, rate limit, budget, response cache, jobs, SSE |
| Guardrails | `src/agent/core/pii_mask.py`, `injection.py` | Mask PII; block injection before the loop |
| Agent loop | `src/agent/core/loop.py`, `guard.py` | `arun` / `aresume`; confirm side effects |
| Retrieval | `src/corpus_mcp/`, `src/agent/adapters/mcp_client.py` | `search_corpus` over HTTP MCP |
| Memory | `src/agent/adapters/json_memory_store.py` | Session SQLite + remember facts |
| Failover | `src/agent/adapters/llm_litellm.py` | Primary model, then `LLM_FALLBACK_MODEL` once |

## Run stack

Copy `.env.example` to `.env` and fill in the placeholders. Build `index_hw03` once (`make poisoned`) on the host, then:

```bash
docker compose up --build
```

That starts Redis, MCP, the API, the job worker, and the website at http://localhost:5173. MCP listens on port **8080** inside the compose network and is not published. The API stays on port **8000** (`POST /ask`, `/ask/stream`, `/jobs/...`). `make ui` is only the Vite dev server on 5173 and expects the API already on 8000. A demo session must be Investor; a non-investor ask is HTTP 403. Set bearer keys via `POST /api-keys` or seed Redis. Compose Redis appends each write to the `redis_data` volume, so jobs, the response cache, rate limits, and key budgets load again when the container is recreated. Local dev without Docker: Redis on `REDIS_URL`, `make mcp` (port 8080), `make api`, and `make job-worker` (or `python main.py job-worker`) so listing-batch / shortlist-compare / confirm run outside the API process. Prefer `MCP_URL` so the API and worker share the HTTP MCP server.

## Job restart

Jobs are durable Redis records plus an arq worker ([ADR 0003](docs/adr/0003-durable-job-worker.md); supersedes [ADR 0002](docs/adr/0002-background-jobs-redis.md)). The API enqueues `run` or `resume`; it does not keep the agent in memory. Killing the API leaves the worker running. Killing the worker leaves Redis at the last saved question index; a new `job-worker` retries from there (finished `result` rows are skipped). Confirm parks a loop checkpoint and `pending_tool` on the record; after API and worker are back, `POST /jobs/{job_id}/confirm` writes `decision` and returns 202; the worker restores the checkpoint and continues later questions. A crash after `effect_started` becomes `error` instead of a second `submit_offer`. Spot progress with `GET /jobs/{job_id}` (`status`, `processed` / `total`, `pending_tool` when waiting). TTL remains `JOB_RECORD_TTL_SECONDS` (default 604800). The earlier hand run under ADR 0002 is in [`results/hw04-audit/restart.md`](results/hw04-audit/restart.md).

## Response Cache

Exact Redis cache on the **stateless** `POST /ask` success path (`stop=answer`, non-empty answer). Key includes normalized question, model, prompt version, autonomy, tool fingerprint, and index_version.

**Do not cache:**

- Requests with session history or a bound `session_id`
- Non-`answer` stops (confirm, max steps, errors)
- Empty answers or answers stored after tool errors
- `agent-eval` and other eval runners (they never read the cache)
- Any response while the daily key budget or rate limit already denied the call

`python main.py api-bench` writes before/after latency under `# Production` in repo-root [`REPORT.md`](REPORT.md) without editing HW03 sections above that heading.

## Agent-eval floor

`make agent-eval` passes `--min-pass 0.50` (the accepted pass rate from P2.G) to `python main.py agent-eval`. The gate in `src/agent_eval/run.py` exits 1 when the overall pass rate is below 0.50. The run calls a live model, so it is paid and human-run: CI does not run it.

## Corpus exposure

`data/chunks.jsonl` stays tracked so a clean clone can build the index (`make rag-all` or `make poisoned`) without re-running ingest; the cost is that the full document text is in the repo, so a public repo publishes that corpus. Per-document result bodies under `results/` are untracked (only `results/**/REPORT.md` is kept).

## Semantic Cache

Stretch on the same Redis client. It stays off until an embedder is attached (`SEMANTIC_CACHE_MIN_COSINE` unset). This is not the RAG SQLite cache (`.cache/answers.sqlite`).

Exact **Response Cache** is checked first. A miss then runs a linear scan of stored vectors in that scope. The vector is the masked question only.

`POST /sessions/{session_id}/ask` can hit when the session id and the history fingerprint match; a different session or a longer history misses; jobs and eval stay uncached; exact **Response Cache** still skips sessions.

## Live stream

`POST /ask/stream` and `POST /sessions/{session_id}/ask` stream the live run. Omitted `autonomy` is `read_only`. Explicit `confirm` or `auto` is HTTP 422 before any event. JSON `POST /ask` still defaults to `confirm`.

Events are `draft_delta` (`text`), `draft_clear`, `tool_start` (`id`, `name`), `tool_result` (`id`, `name`, `status`), then one `done` (`stop`, `answer`, `unverified`, `cached`) or `error` (`stop`, `answer`). `done` is the answer and replaces the draft. A cache hit is `done` with `cached: true` and no draft events. `: heartbeat` comments are keepalives. Admission failures and a busy session (`409`, `session busy`) are HTTP responses before the stream. A failure after the stream is open is one SSE `error` and does not include provider text.

`python main.py stream-ttft --tag <tag> --url http://127.0.0.1:8000 --sample tests/agent/stream_ttft_sample.json` times a live `POST /ask/stream` from the client. The questions, the route label, and the model name are in that file, next to the stream-ttft tests. Pass `--question` (repeatable), `--model`, and `--route` when you are not using `--sample`. The command has no built-in question list or model name. Gateway TTFT is the first `draft_delta`. First tool progress is the first `tool_start`. A cache hit is not a TTFT sample. The gateway log's model-call first content delta, when present, is a separate column. This does not fill TTFT on older JSON `api-bench` or `agent-eval` reports. It writes `evals/runs/<tag>/REPORT.md` and `results/<tag>/REPORT.md`.

Stream cache rows live under `sresp:v1:` and `ssem:v1:`. JSON readers stay on `resp:` and `sem:` and never see the new rows. A legacy string is not treated as a verified stream hit. Only a completed, unflagged answer is stored. Disconnect cancels the run, charges usage (one token per character at `PRICE_IN` / `PRICE_OUT` when the provider sent no usage), and does not write a partial session row or cache record.

Route checks for a human are the table in [`EXCERCISES.md`](EXCERCISES.md).

## Catalog search eval

`GET /search` turns the sentence into filters with `CATALOG_FILTER_MODEL` when `OPENROUTER_API_KEY` is set, and with the keyword parser when that call is missing or unusable. `python main.py catalog-eval` (`make catalog-eval`, optional `TAG=`) scores both on `evals/catalog_search.json`.

`exact` is the share of questions whose filter map matches the gold map. `precision` and `recall` count field values: an extra city and a missed price each cost a point. An empty gold map that stays empty counts as exact. `$/1` is the mean USD per question, `(tokens_in * 0.15 + tokens_out * 0.60) / 1_000_000`. `$/1000` is that mean times 1000. The keyword row is 0. With no API key the report has the keyword row only.

The run writes `evals/runs/<tag>/REPORT.search.md` and `evals/runs/<tag>/catalog-search.json`. A key makes it a paid model call, so CI leaves it out.

