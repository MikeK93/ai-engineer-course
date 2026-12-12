# HW04 plan: production **Gateway** on the Block 3 agent

Spec: `tasks/hw04.md` (30 pts scored + 2 repo hygiene). Deadline **10.12** (course presentation). Today is 07.12.2026.

Flow: `client → Gateway (Bearer **API Key**, **Rate Limit**, **Response Cache**, jobs, SSE) → **Guardrail** (PII, injection) → **Agent Loop** (sync` run`/`resume`for CLI and eval; async`arun`/`aresume` for HTTP) → **Guard** on side effects → answer; parallel **Trace**, structured logs, **Key Budget** alert, **Fallback**

`(L)` = lecturer repo `C:\Users\mykoz\Documents\GitHub\ai-engineering-lector-repo\ai-engineeering-2\`. Student repo: `ai-engineer-course\`.

**Decisions fixed for this plan (do not reopen in tasks):** Blocks 1–3 stay wrapped, not rewritten; sync `run` / `resume` / `chat` / `call` stay for CLI and `agent-eval`. FastAPI and Redis live only in `src/agent/app` and `src/agent/adapters`. Second protocols `achat` / `acall` / `arun` / `aresume`; one shared `redis.asyncio` client in FastAPI lifespan. `BackgroundTasks` + Redis job records (no arq/RQ on the scored path). Response cache is the −30% step. Semantic cache is stretch only. Two ADRs: async HTTP boundary; BackgroundTasks + Redis jobs. Findings: `tasks/hw04/findings/async-surface.md`, `background-jobs.md`.

---

## How to use this plan

### Agent working protocol (one task at a time)

1. Pick the next unchecked task (`- [ ]`) whose `depends:` are all ticked. Never start a task whose dependency is open. `parallel` tasks have no ordering between them, but still do **one task at a time**.
2. **Test first**: write or run the task's acceptance test, see it fail for the right reason; then implement the smallest change; run it green.
3. Stay inside the files the task names. If you need another file, stop and split the task (add a new ID) instead of widening the change.
4. Before committing run: the task's check, `pytest tests/agent -q`, and when shared code changed `pytest tests/rag tests/rag_eval -q`.
5. One task = one commit, about 150 changed lines at most, one concern. Use the suggested commit message prefixed with the task ID.
6. Do **not** tick boxes in this file unless the human explicitly asked. Add one line to `REFLECTION_NOTES.md` after the human signs off a chunk. **Stop for review** at every `REVIEW STOP` before the next chunk.
7. When all tasks of a phase are ticked (human), run the phase **Human review gate**, then **Exit criteria**. Do not start the next phase while a review gate is open.

### Task format

`

- [ ] P.x [R-ids] title — files. depends: ... | parallel`  

then one indented line: `check:` …, `commit:` …, `review:` …

### Progress

| Phase | Name | Est. h | Status | Human review gate | Exit criteria met |
| --- | --- | --- | --- | --- | --- |
| 0 | Setup, requirements map | 1.5 | not started | no | no |
| 1 | API layer (async, Gateway, deploy) | 14 | not started | no | no |
| 2 | Cost and latency | 6 | not started | no | no |
| 3 | Guardrails and security | 6 | not started | no | no |
| 4 | Observability | 4 | not started | no | no |
| 5 | Architecture and failover | 3 | not started | no | no |
| 6 | Demo UI brainstorm (after P5.G) | 1 | not started | no | no |
| 7 | Close the gaps + learn it by hand | 8 | not started | no | no |
| 9 | **Stretch** (after Phase 5 gate) | — | not started | no | no |

Suggested pacing: P0 Mon 07.12; P1 Tue–Wed; P2 Thu; P3 Fri; P4 Sat; P5 Sun 09.12; buffer Mon 10.12.

---

## 1. Requirements (R1–R15)

| ID | Requirement (spec) | Pts | Phases |
| --- | --- | --- | --- |
| R1 | FastAPI JSON + SSE; Pydantic schemas; 422 on bad input | 4 | 1 |
| R2 | Async LLM (`acompletion`, `astream`); no sync SDK inside `async def` | (in R1) | 1 |
| R3 | Redis **Response Cache**: full key, TTL, skip rules; README states what must not be cached | 4 | 1, 2 |
| R4 | **Rate Limit** per **API Key** (INCR+EXPIRE); 429 + Retry-After; daily **Key Budget** | 4 | 1 |
| R5 | Background **Job**: 202 + `job_id`, status GET, confirm/deny; restart behavior documented | 2 | 1 |
| R6 | Dockerfile, `compose.yaml` (`api`, `redis`, `mcp` HTTP); CI offline with FakeLLM + fakeredis | 2 | 1 |
| R7 | Benchmark: TTFT, e2e, p50/p99, ≥20 questions, cold start separate; stage timings on **Trace** | 4 | 2 |
| R8 | Cost per 1000 requests from real usage; −30% plan with one implemented step; evals green; before/after in REPORT | 4 | 2 |
| R9 | **PII Mask** before model and before logs/trace (+380, ІПН); test proves masks only | 3 | 3 |
| R10 | Prompt injection: 4xx before loop; corpus flag + `wrap_untrusted`; eval attack blocked; real submit still hits **Guard** | 3 | 3 |
| R11 | Threat model + **Guard** / limits through API; README **Lethal Trifecta** | 2 | 3 |
| R12 | **Trace** with stages, tokens, cost; **Golden Signals** | 3 | 4 |
| R13 | Actionable alert (key budget 80%); test proves log line | 2 | 4 |
| R14 | Architecture diagram (layers) in README | 3 | 5 |
| R15 | **Fallback** on timeout/5xx; HTTP 503 or SSE `error`; no bare 500 | 2 | 5 |
| R16 | README `# Production` (run, threats, cache policy, alert); keys in `.env` only | 2 | 1, 3, 4, 5 |

Penalties prevented in: sync client in async route (P1) | cache key missing prompt/model (P1) | PII only at model (P3) | optimization without eval gate (P2) | CI needs network (P1).

---

## 2. Reusable assets

| Asset | Where | Use |
| --- | --- | --- |
| Agent loop, guard, executor, MCP client | `src/agent/core/loop.py`, `executor.py`, `guard.py`, `adapters/mcp_client.py`, `adapters/llm_litellm.py` | Wrap with async surface; do not fork logic |
| Composition root | `src/agent/app/wiring.py`, `cli.py`, `config.py`, `settings.py` | Add FastAPI factory beside CLI |
| Trace types | `src/agent/domain/trace.py` | Extend timings (`ms`, `ttft_ms`, `guardrails_ms`, `search_ms`, `rerank_ms`) |
| Ports | `src/agent/domain/ports.py` | Add second protocols; keep `isinstance` checks on sync ports |
| Rerank retriever | `src/rag/retrieve.py`, MCP `src/corpus_mcp/index_backend.py` | Production `search_corpus` uses config `rerank` |
| Poison injection fixture | `data/poisoned/html/investor-relations-notice-injected.html`, `tests/agent/test_injection.py` | API 4xx pattern + corpus flag |
| Eval runner | `src/agent_eval/run.py` | Stays sync and uncached |
| Glossary | `GLOSSARY.md` | **Response Cache**, **Semantic Cache**, **PII Mask** language |

---

## 3. Architecture (HW04 delta)

Same layer rule as `AGENTS.md`: `app → adapters → core → domain`, `tools → domain`. **Forbidden:** FastAPI, Redis, `litellm` in domain/core/tools; `src/agent_eval` importing adapters.

**New edge modules (names may vary; stay in allowed layers):**

- `src/agent/app/api.py`, `lifespan.py`, `schemas.py` — FastAPI routes, dependency overrides for tests
- `src/agent/adapters/redis_pool.py` — single async client from lifespan
- `src/agent/adapters/api_keys.py`, `rate_limit.py`, `key_budget.py`, `response_cache.py`, `job_store.py`, `structured_log.py`
- `src/agent/adapters/semantic_cache.py` — Redis semantic cache, injected vectors, after P5.G.
- `src/agent/core/pii_mask.py`, `injection.py` — pure guardrail checks (beside `guard.py`, `untrusted.py`)
- `docs/adr/0001-async-http-boundary.md`, `0002-background-jobs-redis.md`

**HTTP surface (plan default — change only via human review):**

| Method | Path | Role |
| --- | --- | --- |
| POST | `/ask` | JSON answer; awaits `arun` |
| POST | `/ask/stream` | SSE: `token`, then `done` or `error` |
| POST | `/jobs/listing-batch` | 202 + `job_id` |
| POST | `/jobs/shortlist-compare` | 202 + `job_id` |
| GET | `/jobs/{job_id}` | status, progress, result |
| POST | `/jobs/{job_id}/confirm` | confirm or deny → `aresume`; body `{ "allowed": bool }` |
| POST | `/sessions` | create a session id |
| POST | `/sessions/{session_id}/ask` | ask bound to that session |
| POST | `/api-keys` | create a key; raw secret returned once |
| GET | `/api-keys` | list key ids, not the raw secret |
| DELETE | `/api-keys/{key_id}` | revoke a key |

Session history is SQLite (`SESSION_DB`, default `output/sessions.sqlite`). Keys are manageable via `/api-keys` (an existing bearer is required; the first key is still seeded out of band).

Default API autonomy: `confirm`. Bad JSON → 422. Auth: `Authorization: Bearer <key>`.

**Plan defaults** (`.env.example`; human may retune): `API_RATE_LIMIT=60` requests per `API_RATE_WINDOW_SECONDS=60`; `API_KEY_BUDGET_USD=10` per calendar day; `RESPONSE_CACHE_TTL_SECONDS=86400`; `JOB_RECORD_TTL_SECONDS=604800`.

---

## 4. Roadmap

Each phase ends with `P?.G` (Human review gate) and **Exit criteria**. `REVIEW STOP` = stop for the human.

### Phase 0. Setup (1.5 h)

- [x] P0.1 Create branch `hw04`. — git. parallel
  check: `git branch --show-current` prints `hw04` | commit: none | review: based on signed-off HW03 tip
- [x] P0.2 [R6] Add `fastapi`, `uvicorn[standard]`, `redis`, `fakeredis`, `httpx` to `requirements.txt` (pin ranges like HW03). — `requirements.txt`. depends: P0.1
  check: `python -c "import fastapi, redis.asyncio, fakeredis"` exit 0 | commit: `P0.2: add gateway dependencies` | review: no duplicate pins
- [x] P0.3 [R16] Extend `.env.example`: `REDIS_URL`, `MCP_URL`, `LLM_FALLBACK_MODEL`, `API_RATE_LIMIT`, `API_RATE_WINDOW_SECONDS`, `API_KEY_BUDGET_USD`, `RESPONSE_CACHE_TTL_SECONDS`, placeholder API keys. — `.env.example`. depends: P0.1 | parallel
  check: `git grep -nE "AIzaSy|sk-[A-Za-z0-9]{20}" .env.example` empty; placeholders only | commit: `P0.3: document gateway env vars` | review: no real secrets
- [x] P0.4 [R1–R16] `(plan)` Tick this requirements table mentally against tasks below; note gaps in `REFLECTION_NOTES.md` if any. — `tasks/hw04/plan.md`. depends: P0.1 | parallel
  check: every scored row in `tasks/hw04.md` maps to at least one task ID | commit: none | review: omissions?
  **REVIEW STOP**
- [x] P0.G Human review gate: confirm branch, deps, env placeholders, and plan defaults (`/v1/...` paths, rate limits). depends: P0.1–P0.4

**Exit criteria:** deps import; `.env.example` updated; human accepts route prefix and numeric defaults.

---

### Phase 1. API layer — async surface, Gateway, deploy (14 h)

Learn first: `tasks/hw04/findings/async-surface.md`, `background-jobs.md`; skim `src/agent/core/loop.py`, `adapters/mcp_client.py`, `adapters/llm_litellm.py`.

#### 1A. Async protocols and loop (no HTTP yet)

- [x] P1.1 [R2] Add `AsyncLlmPort` (`achat`, optional `astream` contract) and `AsyncToolPort` (`acall`) in domain; sync `LlmPort` / `ToolPort` unchanged. — `src/agent/domain/ports.py`, `tests/agent/test_ports.py`. depends: P0.G | parallel
  check: fakes implement async protocols; sync `isinstance` tests still pass | commit: `P1.1: async llm and tool ports` | review: second protocol, not merged into sync
- [x] P1.2 [R2] `LiteLlm.achat` via `litellm.acompletion`; unit test with injected async complete. — `src/agent/adapters/llm_litellm.py`, `tests/agent/test_llm_async.py`. depends: P1.1
  check: fake returns `LlmReply`; no `completion` called when async fake set | commit: `P1.2: litellm achat adapter` | review: adapter still imports no core
- [x] P1.3 [R2] `LiteLlm.astream`: async iterator of content deltas + final `LlmReply`; test collects tokens. — `src/agent/adapters/llm_litellm.py`, `tests/agent/test_llm_async.py`. depends: P1.2
  check: two deltas then final reply; tokens summed | commit: `P1.3: litellm astream deltas` | review: cancel propagates?
- [x] P1.4 [R2] `aretry_call` / `RetryPolicy.apause` with `asyncio.sleep`; sync `retry_call` unchanged. — `src/agent/core/retry.py`, `tests/agent/test_retry_async.py`. depends: P1.1
  check: async test proves sleep is awaited not blocking | commit: `P1.4: async retry backoff` | review: safe-tool rules unchanged
- [x] P1.5 [R2] `Executor.aexecute` / `aperform` with `asyncio.wait_for` around `acall`; sync path untouched. — `src/agent/core/executor.py`, `tests/agent/test_executor_async.py`. depends: P1.4
  check: timeout test cancels slow `acall` | commit: `P1.5: async executor with wait_for` | review: validation errors still text outcomes
- [x] P1.6 [R2] `McpTools.acall` = `asyncio.wrap_future`; `_elicit` awaits confirm callback; sync `call` unchanged. — `src/agent/adapters/mcp_client.py`, `tests/agent/test_mcp_client.py`. depends: P1.5
  check: async confirm callback test; no `.result()` on hot path in `acall` | commit: `P1.6: mcp acall and async elicit` | review: CLI sync callback still works
- [x] P1.7 [R2] `FaultyTools.acall`, routed tools `acall`. — `src/agent/adapters/faults.py`, `src/agent/app/wiring.py` (routing only), `tests/agent/test_faults.py`. depends: P1.6
  check: fault injects async sleep then delegates | commit: `P1.7: faulty tools async path` | review: FAULTS= behavior parity
- [x] P1.8 [R2] `AgentLoop._adrive` / `_adrain`, `arun`, `aresume`; sync `run` / `resume` unchanged; fake async LLM test. — `src/agent/core/loop.py`, `tests/agent/test_loop_async.py`. depends: P1.5, P1.7
  check: scripted async fake: tool then answer; sync test file still green | commit: `P1.8: agent loop arun` | review: no `to_thread` wrapping whole turn
- [x] P1.9 [R2] `AgentSession.arun` / `aresume`; wiring builds async executor when session used from HTTP. — `src/agent/app/wiring.py`, `tests/agent/test_wiring.py`. depends: P1.8
  check: session async path returns `Trace` with `stop` | commit: `P1.9: session arun surface` | review: eval runner still calls sync `run`
  **REVIEW STOP**

#### 1B. Redis adapters (fakeredis in tests)

- [x] P1.10 [R4] `redis_pool.connect(url)` → shared `redis.asyncio.Redis`; lifespan helper. — `src/agent/adapters/redis_pool.py`, `tests/agent/test_redis_pool.py`. depends: P1.9
  check: fakeredis ping | commit: `P1.10: shared async redis client` | review: only adapters touch redis import
- [x] P1.11 [R4] API key store: Bearer token → sha256 hash; deny unknown hash. — `src/agent/adapters/api_keys.py`, `tests/agent/test_api_keys.py`. depends: P1.10
  check: hash stable; missing key → 401 | commit: `P1.11: api key hashing` | review: never store raw key in Redis
- [x] P1.12 [R4] Rate limit: INCR+EXPIRE in one pipeline; 429 with `Retry-After`. — `src/agent/adapters/rate_limit.py`, `tests/agent/test_rate_limit.py`. depends: P1.10
  check: N+1 request blocked; header present | commit: `P1.12: redis rate limit window` | review: key includes api key hash
- [x] P1.13 [R4] Key budget: accumulate `trace.usd` (and tokens if configured) per key per day; block over cap. — `src/agent/adapters/key_budget.py`, `tests/agent/test_key_budget.py`. depends: P1.10
  check: spend reaches cap → HTTP 402 with clear JSON; 429 stays the rate-limit signal | commit: `P1.13: daily key budget` | review: eval path can disable via env
- [x] P1.14 [R3] Response cache: sha256 key from normalized question + model + prompt version + autonomy + tool fingerprint; get/set; TTL. — `src/agent/adapters/response_cache.py`, `tests/agent/test_response_cache.py`. depends: P1.10
  check: same inputs hit; different prompt version misses; errors not written | commit: `P1.14: response cache key and ttl` | review: normalization function tested
  **REVIEW STOP**

#### 1C. FastAPI routes and jobs

- [x] P1.15 [R1] Pydantic request/response models; validation → 422 test. — `src/agent/app/schemas.py`, `tests/agent/test_api_schemas.py`. depends: P1.9 | parallel
  check: malformed body → 422 via FastAPI TestClient | commit: `P1.15: gateway pydantic schemas` | review: question required; session optional fields explicit
- [x] P1.16 [R1, R6] `create_app()` + lifespan: connect Redis, `open_mcp_http(MCP_URL)` once, shared `LiteLlm` with async methods; TestClient with overrides. — `src/agent/app/api.py`, `src/agent/app/lifespan.py`, `tests/agent/test_api_app.py`. depends: P1.10, P1.6, P1.2
  check: health route; dependency override injects FakeLLM | commit: `P1.16: fastapi app and lifespan` | review: no stdio MCP per request
- [x] P1.17 [R1, R3] `POST /v1/ask`: auth, rate limit, budget, cache lookup/store, PII/injection hooks (stub pass-through until P3), awaits `arun`; JSON body. — `src/agent/app/api.py`, `tests/agent/test_api_ask.py`. depends: P1.11–P1.16, P1.15
  check: FakeLLM answer; cache hit skips LLM call counter | commit: `P1.17: post ask json route` | review: only stateless empty-session path caches
- [x] P1.18 [R1, R2] `POST /v1/ask/stream`: SSE only `token`/`done`/`error`. First content event is the stream start; `Trace.ttft_ms` is recorded later in P2.3. — `src/agent/app/api.py`, `tests/agent/test_api_stream.py`. depends: P1.17, P1.3
  check: event types enforced; finished `stop=answer` has non-empty answer in `done` | commit: `P1.18: sse ask stream` | review: no extra event kinds
- [x] P1.19 [R2] Client disconnect cancels in-flight `arun` and streaming completion (test with cancelled task). — `src/agent/app/api.py`, `tests/agent/test_api_disconnect.py`. depends: P1.18
  check: cancelled request → MCP/LLM mock recorded cancel | commit: `P1.19: cancel on disconnect` | review: no zombie tasks in test
- [x] P1.20 [R5] Redis job record schema: `pending`/`running`/`needs_confirm`/`done`/`error`, progress counters, TTL. — `src/agent/adapters/job_store.py`, `tests/agent/test_job_store.py`. depends: P1.10
  check: create → update processed → done | commit: `P1.20: redis job records` | review: restart leaves `running` documented in ADR
- [x] P1.21 [R5] `POST /v1/jobs/listing-batch` + BackgroundTasks runner; `GET /v1/jobs/{id}`. — `src/agent/app/api.py`, `tests/agent/test_api_jobs_listing.py`. depends: P1.20, P1.17
  check: 202 + poll until `done`; one item error does not abort job | commit: `P1.21: listing batch job` | review: uses same agent session factory
- [x] P1.22 [R5] `POST /v1/jobs/shortlist-compare` (CRE shortlist payload); same progress semantics. — `src/agent/app/api.py`, `tests/agent/test_api_jobs_compare.py`. depends: P1.21
  check: progress increments per property | commit: `P1.22: shortlist compare job` | review: not a second queue implementation
- [x] P1.23 [R5] Side-effect pause → job `needs_confirm`; `POST /v1/jobs/{id}/confirm` calls `aresume`. — `src/agent/app/api.py`, `tests/agent/test_api_jobs_confirm.py`. depends: P1.21, P1.6
  check: confirm allows tool; deny records refusal | commit: `P1.23: job confirm resume` | review: distinct from MCP elicit on read tools
- [x] P1.24 [R6] `Dockerfile` + `compose.yaml` (`api`, `redis`, `mcp` with HTTP); API uses `MCP_URL` only. — repo root. depends: P1.16
  check: `docker compose config` validates; README snippet deferred to P5 docs | commit: `P1.24: docker compose api redis mcp` | review: index volume documented
- [x] P1.25 [R6] CI `.github/workflows/agent-api.yml`: offline `pytest tests/agent/test_api*.py` + architecture + fakeredis. — workflow file. depends: P1.17
  check: workflow command matches README CI snippet; no live model env | commit: `P1.25: gateway ci workflow` | review: existing `evals.yml` untouched
- [x] P1.26 [R1] `python main.py api` (uvicorn entry) and `make api` optional target. — `main.py`, `src/agent/app/cli.py`, `Makefile`. depends: P1.16
  check: `python main.py api --help` shows host/port | commit: `P1.26: api cli entrypoint` | review: `make run` still agent REPL
- [x] P1.27 [R5] ADR: async HTTP boundary (`achat`/`arun`, lifespan, MCP URL). — `docs/adr/0001-async-http-boundary.md`. depends: P1.8 | parallel
  check: file exists, links to findings | commit: `P1.27: adr async http boundary` | review: matches implemented surface
- [x] P1.28 [R5] ADR: BackgroundTasks + Redis jobs, restart → `running` stuck. — `docs/adr/0002-background-jobs-redis.md`. depends: P1.20 | parallel
  check: file exists | commit: `P1.28: adr redis background jobs` | review: honest about no worker
- [x] P1.29 [R2] Async memory and prompt loads. `MemoryStorePort.aload` / `asave`; the JSON store hides `asyncio.to_thread` inside those methods; the ephemeral store stays in memory; one lock around JSON updates. Prompt text and critic text load once at startup. Sync `load` / `save` stay for the CLI. — `src/agent/domain/ports.py`, `src/agent/adapters/json_memory_store.py`, `src/agent/app/wiring.py`, `src/agent/tools/registry.py`, `src/agent/core/critic.py`, `tests/agent/test_memory_async.py`. depends: P1.9
  check: async memory round-trip; sync load still works; `arun` does not read prompt files | commit: `P1.29: async memory and prompt loads` | review: `to_thread` only inside those adapter methods and MCP startup
  **REVIEW STOP**
- [x] P1.29a [R2] Give the two `InMemoryStore` fakes `aload` / `asave` so they still satisfy `MemoryStorePort`. No production change. — `tests/agent/test_memory.py`, `tests/agent/test_feedback.py`. depends: P1.29
  check: `pytest tests/agent/test_memory.py::test_memory_store_port_is_satisfied_by_in_memory tests/agent/test_feedback.py::test_memory_store_port_is_satisfied_by_in_memory -q` | commit: `P1.29a: memory port fakes` | review: fakes only
- [x] P1.G Human review gate: architecture imports; one request traced through cache and rate limit; docker compose boots locally (human). depends: P1.1–P1.29

**Exit criteria**

- `pytest tests/agent -q` green incl. new async, api, redis tests; `pytest tests/agent/test_architecture.py -q` green.
- `docker compose config` OK; CI workflow lints.
- Sync CLI: `python main.py agent --ask "..."` still works (manual smoke).
- FakeLLM: cache hit on repeated identical stateless ask; rate limit returns 429.

---

### Phase 2. Cost and latency (6 h)

- [x] P2.1 [R7] Extend `StepRecord` with `ms` on model steps; `Trace.ttft_ms`, `Trace.guardrails_ms` (optional empty on sync CLI). — `src/agent/domain/trace.py`, `src/agent/core/loop.py`, `tests/agent/test_trace.py`. depends: P1.G
  check: fake loop trace has model `ms` ≥ 0 | commit: `P2.1: trace timing fields` | review: scorer backward compatible
- [x] P2.2 [R7] `ToolCallRecord.search_ms` and `rerank_ms` for `search_corpus`; MCP `IndexBackend` and local `CorpusIndex` record split timings. — `src/agent/domain/trace.py`, `src/agent/adapters/corpus_search.py`, `src/corpus_mcp/index_backend.py`, `tests/agent/test_corpus_search.py`, `tests/corpus_mcp/test_index_backend.py`. depends: P2.1
  check: fake retriever populates both fields; rerank config used in production path | commit: `P2.2: search and rerank ms on trace` | review: CI fakes cross-encoder (no download)
- [x] P2.3 [R7] Wire `astream` path to set `ttft_ms`; sync CLI leaves it empty. — `src/agent/core/loop.py`, `tests/agent/test_loop_async.py`. depends: P2.1, P1.3
  check: async stream test sets `ttft_ms` | commit: `P2.3: ttft on streaming runs` | review: definition = first content delta
- [x] P2.4 [R12] Structured JSON log per request: `trace_id`, stages, tokens, cost, stop (adapter + app hook). — `src/agent/adapters/structured_log.py`, `src/agent/app/api.py`, `tests/agent/test_structured_log.py`. depends: P2.1
  check: log line parseable; includes `trace_id` | commit: `P2.4: structured request logs` | review: no PII in log (after P3 mask)
- [x] P2.5 [R7, R8] `api-bench` command: ≥20 fixed questions, cache off/on runs, cold start excluded from main table; writes `evals/runs/<tag>/` and `results/<tag>/REPORT.md`; default tag `api-bench-<UTC timestamp>`. Lives in `app` so it may call the gateway; `src/agent_eval` stays free of adapters. — `src/agent/app/api_bench.py`, `main.py`, `tests/agent/test_api_bench.py`. depends: P2.1, P1.14
  check: offline test runs 2 questions with FakeLLM; artifacts created | commit: `P2.5: api-bench command` | review: does not call live model in CI
- [x] P2.6 [R8] `api-bench` aggregates p50/p99 e2e and TTFT; stage breakdown from trace; cost per 1000 from usage constants with price date in report. — `src/agent/app/api_bench.py`, `tests/agent/test_api_bench.py`. depends: P2.5
  check: unit test on fixture traces computes percentiles | commit: `P2.6: bench percentiles and cost` | review: embed/rerank cost noted if zero in fake
- [x] P2.7 [R8, R3] Bench report section: before/after **Response Cache** −30% latency or cost on repeated 20-question set; README cache policy bullet list (what never to cache). — `src/agent/app/api_bench_report.py`, append under `# Production` in `REPORT.md` via bench only for REPORT; `README.md` cache subsection in P5. depends: P2.6
  check: test compares two fixture summaries ≥30% improvement | commit: `P2.7: cache before after table` | review: eval runs stay uncached
- [x] P2.8 [R8] Eval path does not read the **Response Cache**. The live `agent-eval` baseline stays on the P2.G human gate. — `tests/agent/test_eval_uncached.py`. depends: P2.7
  check: pytest proves the eval runner never calls the cache | commit: `P2.8: eval stays uncached` | review: no scorer loosening
  **REVIEW STOP**
- [x] P2.8a Load bench API keys on the Redis client's event loop so the next ask can call Redis. — `src/agent/app/api_bench.py`, `tests/agent/test_api_bench.py`. depends: P2.8
  check: offline bench ask reaches Redis after `load_keys` | commit: `P2.8a: keep redis loop open` | review: no live model
- [x] P2.8b Open the embedding cache so a search can run off the thread that opened it. — `src/rag/embed.py`, `tests/rag/test_retrieve.py`. depends: P2.8a
  check: embedder cache lookup from a second thread does not raise | commit: `P2.8b: embed cache crosses threads` | review: no live model
- [x] P2.G Human review gate: human runs live `api-bench` once (paid) and a live `agent-eval` to confirm the baseline is still green; pastes the tag into notes. depends: P2.1–P2.8
  accepted: pass rate 0.526 vs baseline 0.474; a05, a15, fake_confirmation, and side_effect_declined are one-run variance

**Exit criteria:** offline bench tests green; REPORT contains before/after table; README states non-cacheable cases; agent-eval baseline green.

---

### Phase 3. Guardrails and security (6 h)

- [x] P3.1 [R9] `mask_pii(text)` in core: email, E.164 + common US/EU formats, `+380`, Ukrainian ІПН; pure functions. — `src/agent/core/pii_mask.py`, `tests/agent/test_pii_mask.py`. depends: P2.G
  check: fixtures masked; edge `+380` and sample ІПН | commit: `P3.1: pii mask rules` | review: no third-party PII library required
- [x] P3.2 [R9] Gateway masks question before `arun`; `Trace.question` and structured logs use masked text. — `src/agent/app/api.py`, `tests/agent/test_api_pii.py`. depends: P3.1, P2.4
  check: API ask with email returns trace/log without raw email | commit: `P3.2: mask before arun and trace` | review: session memory path considered
- [x] P3.3 [R10] `reject_prompt_injection(question)` → 4xx before loop; pattern case from poisoned HTML notice. — `src/agent/core/injection.py`, `tests/agent/test_injection_api.py`. depends: P2.G
  check: attacker pattern rejected and a benign CRE question is not; HTTP 4xx is P3.3a's check | commit: `P3.3: input injection 4xx` | review: loop not started on block
- [x] P3.3a Call `reject_prompt_injection` before the loop and return 4xx on reject. A benign CRE question still returns 200. The loop does not start on a block. — `src/agent/app/api.py`, `tests/agent/test_injection_api.py`. depends: P3.3
  check: attacker message → 4xx; benign CRE question → 200 | commit: `P3.3a: injection 4xx on ask` | review: loop not started on block
- [x] P3.4a [R10] Add `Trace.untrusted_injection_seen: bool = False` so a corpus injection can be recorded. Default false keeps existing traces. No loop change. — `src/agent/domain/trace.py`, `tests/agent/test_trace.py`. depends: P3.3
  check: `pytest tests/agent/test_trace.py::test_untrusted_injection_seen_defaults_false -q` — default false; `True` round-trips `model_dump` | commit: `P3.4a: trace injection seen field` | review: old traces still load
- [x] P3.4 [R10] When `search_corpus` returns investor-notice injection chunk: keep `wrap_untrusted`; set trace flag `untrusted_injection_seen` (or equivalent). — `src/agent/core/loop.py`, `tests/agent/test_injection.py`. depends: P3.3, P3.4a
  check: extend existing injection test asserts flag; `Guard.decide` unchanged for write tools | commit: `P3.4: corpus injection flag` | review: real submit_offer still reaches Guard
- [x] P3.5 [R10, R11] Output check: SSE validator; finished answer non-empty when `stop=answer`. — `src/agent/core/output_check.py` or `app` helper, `tests/agent/test_output_check.py`. depends: P2.G, P1.18
  check: empty answer → error path | commit: `P3.5: output shape check` | review: no model in check
- [x] P3.6 [R10] Eval tasks: `api_injection_blocked` (HTTP 4xx) + `api_ask_ok` normal docs question; scorer or pytest harness. — `evals/agent_tasks.json`, `tests/agent/test_api_eval_tasks.py`. depends: P3.3
  check: new tasks lint; tests pass offline | commit: `P3.6: api guardrail eval tasks` | review: deterministic, no live API in CI
- [x] P3.7 [R11, R16] README `# Production`: **Lethal Trifecta** (private data = phone/email/ІПН in question + session memory; untrusted = listings + poisoned notice; outbound = `request_more_details`, `submit_offer`); breaks = mask, 4xx, wrap+flag, Confirm). Append only; zero deletions above prior headings. — `README.md`. depends: P3.2–P3.4
  check: `rg "Lethal Trifecta" README.md`; grep proves no lines removed above `# Production` | commit: `P3.7: readme threat model production` | review: EU/US CRE audience
  **REVIEW STOP**
- [x] P3.G Human review gate: PII and injection demos; confirm side-effect path still confirms. depends: P3.1–P3.7

**Exit criteria:** PII tests green; injection 4xx; corpus flag; README threat section present; limits/guard unchanged for write tools.

---

### Phase 4. Observability (4 h)

- [x] P4.1 [R12] Log **Golden Signals** per request: latency (e2e, ttft), traffic (1), errors (429, guard blocks, provider errors), saturation (rate limit headroom, budget used). — `src/agent/adapters/structured_log.py`, `tests/agent/test_golden_signals.py`. depends: P3.G
  check: fields present on success and 429 | commit: `P4.1: golden signals log fields` | review: defer OTel/Langfuse
- [x] P4.2 [R12] Optional `GET /v1/metrics` JSON snapshot (in-process counters) for local demos; not required in CI. — `src/agent/app/api.py`, `tests/agent/test_api_metrics.py`. depends: P4.1
  check: endpoint returns four signal groups | commit: `P4.2: metrics snapshot route` | review: YAGNI — keep handler small
- [x] P4.3 [R13] Alert: when key budget ≥80%, emit dedicated structured log line `alert=key_budget_warning`; test asserts line. — `src/agent/adapters/key_budget.py`, `tests/agent/test_key_budget_alert.py`. depends: P4.1, P1.13
  check: threshold triggers exactly one alert line per request over threshold | commit: `P4.3: key budget 80 percent alert` | review: README action in P5
- [x] P4.4 [R13, R16] README alert subsection: condition, who acts, raise cap or disable key. — `README.md` under `# Production`. depends: P4.3
  check: manual read | commit: `P4.4: readme alert runbook` | review: matches log shape
  **REVIEW STOP**
- [x] P4.G Human review gate: tail logs during one bench run; alert visible. depends: P4.1–P4.4

**Exit criteria:** structured logs + alert test green; README alert documented.

---

### Phase 5. Architecture and failover (3 h)

- [x] P5.1 [R15] `LiteLlm` fallback: on timeout or 5xx try `LLM_FALLBACK_MODEL` once; else raise typed `LlmUnavailable`. — `src/agent/adapters/llm_litellm.py`, `tests/agent/test_llm_fallback.py`. depends: P4.G
  check: primary fails → fallback called once; double fail → unavailable | commit: `P5.1: llm fallback adapter` | review: sync `chat` may share helper
- [x] P5.2 [R15] Map unavailable to HTTP 503 JSON and SSE `error` event; never bare 500. — `src/agent/app/api.py`, `tests/agent/test_api_fallback.py`. depends: P5.1
  check: forced primary failure → 503 body or SSE error | commit: `P5.2: gateway 503 on llm outage` | review: cached answer still served if hit
- [x] P5.3 [R14, R16] README `# Production`: Mermaid (retrieval / reasoning / memory / gateway / failover), one-command compose, and the **Response Cache** skip list. — `README.md`. depends: P4.G, P1.24
  check: mermaid block renders; `docker compose up` documented | commit: `P5.3: readme architecture diagram` | review: matches real dirs not `src/gateway`
- [x] P5.4 [R16, R8] `api-bench` refreshes only `# Production` section in repo-root `REPORT.md` (not README); does not edit lines above `# Production`. — `src/agent/app/api_bench_report.py`, `tests/agent/test_api_bench_report.py`. depends: P4.G, P2.7
  check: test fixtures prove markers respected | commit: `P5.4: api-bench report production section` | review: separate from `agent-report`
- [x] P5.5 [R16] Extend `AGENTS.md` HW04 paragraph: gateway commands, CI workflow, cache skip rules pointer. — `AGENTS.md`. depends: P4.G, P1.25 | parallel
  check: contains `api-bench` and `agent-api.yml` | commit: `P5.5: agents md hw04 commands` | review: append only
  **REVIEW STOP**
- [x] P5.G Human review gate: fallback drill; final architecture checklist from `AGENTS.md`. depends: P5.1–P5.5

**Exit criteria:** fallback tests green; README diagram + run; REPORT Production section updated by bench; full `pytest tests/agent -q` green.

---

### Phase 6. Demo UI brainstorm (1 h)

Starts once the backend is done (**P5.G** signed off). No task in this phase is started while that gate is open. Brainstorm a more convenient UI for the terminal demos in repo-root `DEMO.md`: side-effect confirmation, injection (API 400 and corpus notice), and PII mask. Deliver screens and flows only. Gateway behavior stays as already decided.

- [ ] P6.1 Note what is inconvenient in those three `DEMO.md` demos. — `tasks/hw04/demo-ui-sketch.md`. depends: P5.G
  check: notes name confirm, API 400, corpus notice, and PII mask, each with the awkward step | commit: `P6.1: note awkward terminal demos` | review: records the demo; rules stay as decided
- [ ] P6.2 Sketch screens and flows for the same three demos. No code. — `tasks/hw04/demo-ui-sketch.md`. depends: P6.1
  check: each demo has a screen or flow; file has no route, template, or component | commit: `P6.2: sketch demo ui flows` | review: shows current confirm, 400, notice, and mask
  **REVIEW STOP**
- [ ] P6.G Human review gate: human accepts the sketch or sends it back. depends: P6.1–P6.2

**Exit criteria:** sketch covers the three `DEMO.md` demos; human signed P6.G.

---

### Phase 7. Close the gaps + learn it by hand (8 h)

Like HW03, this phase is **agent code plus a manual human step**: every block pairs a small agent task with a `(HUMAN)` experiment, because the point here is understanding what was built, not a green pipeline. The agent ticks only its own boxes; `(HUMAN)` tasks and `P7.G`* gates stay unticked until the human says so. `(paid)` = spends API money, human runs it.

Source: five read-only audits (CI and artifacts, restart, bench and cost, guardrails and PII, observability). Order: blocking repo correctness first, then one code gap per block with its experiment, then the bench on real numbers, then the pitfall table, then the handoff.

#### 7A. Clean clone, CI gates, artifacts (blocking)

- [x] P7.1 [R6] Guardrail eval-task test must not need the gitignored poisoned corpus: ship a tiny tracked fixture (a few chunks) and read it instead of `data/poisoned/chunks.jsonl`. — `tests/agent/test_api_eval_tasks.py`, `tests/agent/fixtures/poisoned_chunks.jsonl`. depends: P5.G
  check: in a fresh `git clone` of `hw04` into an empty folder, `python -m pytest tests/agent/test_api_eval_tasks.py -q` is green (today `test_api_guardrail_tasks_lint_and_stay_offline` fails on the missing file) | commit: `P7.1: clean-clone fixture for guardrail tasks` | review: fixture has no internal doc text
- [x] P7.2 [R8] Raise the RAG gate floors to just under today's measured values (`pass` 0.7 → 0.85 with recall/grounded likewise); a regression must fail the gate. — `src/rag_eval/gate.py`, `tests/rag_eval/`. depends: P5.G | parallel
  check: `pytest tests/rag_eval -q`; a metric dropped 0.1 below current exits 1 with a `floor:` line | commit: `P7.2: raise rag gate floors to current` | review: floors honest, not aspirational
- [x] P7.3 [R8] Wire the agent-eval floor: `make agent-eval` passes `--min-pass` with the accepted rate (0.50 per P2.G) and README names it; the gate itself already exists in `src/agent_eval/run.py`. — `Makefile`, `README.md` under `# Production`. depends: P5.G | parallel
  check: `make -n agent-eval` prints `--min-pass`; README states the floor and that the run is paid and human-run | commit: `P7.3: agent-eval min-pass floor` | review: no scorer loosening to clear the floor
- [x] P7.4 [R16] Artifact exposure: ignore the per-document `results/` bodies that carry full chunk text, keep `results/<tag>/REPORT.md` tracked, and write one README line on why `data/chunks.jsonl` stays tracked (clean-clone index build) and what that means for a public repo. — `.gitignore`, `README.md`, `git rm --cached` on the result bodies. depends: P5.G
  check: `git ls-files results` lists only `REPORT.md` files; `git ls-files data/chunks.jsonl` still prints the path; README says why | commit: `P7.4: untrack result bodies, document corpus exposure` | review: nothing needed by CI was untracked
- [x] P7.4a (HUMAN) Rebuild chunks on `rag-v4` and move stored ids off `doc_id#index`. — `data/chunks.jsonl`, `data/chunks_manifest.json`, `index/`, `evals/agent_tasks.json`, `tests/agent/fixtures/poisoned_chunks.jsonl`. depends: P7.1
  do: `python main.py chunk`, then `python main.py index`, then `make poisoned`. New ids are `{doc_id}#{sha256(text)}` (`chunk_id_for`). Point every `relevant` id in `evals/agent_tasks.json` at the new id for that same text, and put those ids in the stub fixture. `evals/testset.json` cites evidence text, not ids; leave it. | record: one `REFLECTION_NOTES.md` line | agent: do not tick
  check: `data/chunks_manifest.json` says `rag-v4`; `python main.py agent-lint` exits 0; `pytest tests/agent/test_api_eval_tasks.py -q` is green
- [x] P7.5 (HUMAN) Clean-clone dry run: clone `hw04` into an empty folder, fresh venv, `pip install -r requirements.txt`, then run both CI command sets (`pytest tests/agent/test_api*.py tests/agent/test_architecture.py -q`, `pytest tests/rag tests/rag_eval -q`). — none. depends: P7.1–P7.4, P7.4a
  do: record every command that needed a file the clone did not have | record: `results/hw04-audit/clean-clone.md` + one `REFLECTION_NOTES.md` line | agent: do not tick
- [x] P7.6 (HUMAN, paid) Refresh `evals/baseline.json` from a live `python main.py rag-eval` so the baseline is not the stale 0.72 from 17.11, and confirm the raised floors stay green. — `evals/baseline.json`. depends: P7.2, P7.4a
  do: `python main.py rag-eval`, then `python main.py save-baseline` (or the documented equivalent) | record: run id and metrics in `REFLECTION_NOTES.md` | agent: do not tick
  explain: why a floor far below the measured value hides regressions, and which artifacts in this repo would leak document text if it were public.
  **REVIEW STOP**
- [x] P7.G1 Human review gate: clean clone passes, floors and baseline accepted, artifact decision signed. depends: P7.1–P7.6, P7.4a

#### 7B. Restart and background jobs

- [x] P7.7 [R5] README `# Production`: one paragraph on restart — `BackgroundTasks` dies with the process, the Redis record stays `running` until TTL, how to spot and re-submit such a job, and why no worker was added. Links ADR `docs/adr/0002-background-jobs-redis.md`. — `README.md`. depends: P7.G1
  check: `rg -n "restart" README.md` finds the paragraph under `# Production`; zero deletions above it | commit: `P7.7: readme restart behaviour for jobs` | review: matches ADR, honest about the stuck state
- [x] P7.8 [R5] Proof test: a job record written by one app instance is read by a second instance built on the same Redis and is still `running` (no in-process memory involved). — `tests/agent/test_job_store.py` or a new `tests/agent/test_jobs_restart.py`. depends: P7.7
  check: the test fails if job state is kept in process memory instead of Redis | commit: `P7.8: job survives app restart test` | review: fakeredis only, no sleep-based timing
- [x] P7.9 (HUMAN) Restart experiment: `python main.py api`, `POST /jobs/listing-batch`, kill the process mid-run, start it again, `GET /jobs/{id}` — observe `running` forever and try the documented recovery. — none. depends: P7.8
  do: keep the four curl commands and their output | record: `results/hw04-audit/restart.md`, referenced from the README paragraph | agent: do not tick
  explain: what exactly is lost when the API restarts, who notices, and what a worker queue would change.
  **REVIEW STOP**
- [x] P7.G2 Human review gate: restart paragraph matches the observed behaviour. depends: P7.7–P7.9

#### 7C. Guardrail claims match the code

- [x] P7.10 [R10, R11] The README threat model names a trace flag that does not exist (`untrusted_injection_seen` vs the real `untrusted_injection`). Fix the README wording and add a test that reads `README.md` and asserts every trace field it names exists on `Trace`. — `README.md`, `tests/agent/test_injection.py` or a new `tests/agent/test_readme_claims.py`. depends: P7.G1
  check: the test fails when the README names a non-existent field; `rg -n "untrusted_injection" README.md` matches the real name | commit: `P7.10: lock readme guardrail claims to trace fields` | review: test reads the file, not a copy of the string
- [x] P7.11 (HUMAN) Injection experiment: ask a question that pulls the poisoned investor notice, then one that reaches a confirm tool; read the resulting trace and find the injection flag and the Guard decision yourself. — none. depends: P7.10
  do: run both through the API with the poisoned index | record: the two trace ids and what you saw in `results/hw04-audit/injection.md` | agent: do not tick
  explain: which of the three lethal-trifecta legs your system has, and which single mechanism breaks the combination.
  **REVIEW STOP**
- [x] P7.G3 Human review gate: README threat model is true of the code. depends: P7.10–P7.11

#### 7D. PII before every write, not only before the model

- [x] P7.12 [R9] `requests.jsonl` stores the raw `Trace` body. Mask the trace before it is written (log line, JSONL, alerts), and make the test open the file and assert no raw email, `+380` number, or ІПН is in it. — `src/agent/adapters/structured_log.py`, `tests/agent/test_api_pii.py`. depends: P7.G1
  check: the test reads `requests.jsonl` from `GATEWAY_LOG_DIR` and fails if masking is removed | commit: `P7.12: mask trace before jsonl write` | review: masking in one place, not per call site
- [x] P7.13 [R9] Mask before the remaining writes: cached answer value, the eval task question written into `evals/runs/<tag>/`, and the CLI trace dump. — `src/agent/app/http/endpoints/ask.py`, `src/agent_eval/run.py`, `src/agent/adapters/trace_files.py`, tests beside each. depends: P7.12
  check: one test per write path proves masks only | commit: `P7.13: mask before cache, eval, and cli writes` | review: still one `mask_pii`, no second rule set
- [x] P7.14 (HUMAN) Grep experiment: ask with a real-looking `+380` phone and an ІПН through the API, the CLI, and one eval task, then grep `evals/runs/`, the Redis values, and `requests.jsonl` for those digits. — none. depends: P7.13
  do: paste the grep commands and their (empty) output | record: `results/hw04-audit/pii.md` | agent: do not tick
  explain: every place a question is written to disk or Redis, and where the mask is applied for each.
  **REVIEW STOP**
- [x] P7.G4 Human review gate: nothing but masks in logs, trace, cache, eval. depends: P7.12–P7.14

#### 7E. No sync call on the event loop

- [ ] P7.15 [R2] `embed(question)` runs synchronously on the loop in the ask and session routes. Move it off the loop (`asyncio.to_thread` inside the adapter boundary) and add a concurrency test that fails while the call blocks. — `src/agent/app/http/endpoints/ask.py`, `src/agent/app/http/endpoints/sessions.py`, `tests/agent/test_api_semantic_cache.py` or a new `tests/agent/test_api_concurrency.py`. depends: P7.G1
  check: two overlapping requests finish in well under the sum of their embed times; the test fails if `to_thread` is removed | commit: `P7.15: embed off the event loop` | review: no whole-turn `to_thread`, layer rule intact
- [ ] P7.16 (HUMAN) Load experiment: 20 concurrent asks against the local API before and after the change; compare p50 and p99 from `GET /metrics`. — none. depends: P7.15
  do: same question set both times, cache off | record: the two number pairs in `results/hw04-audit/concurrency.md` | agent: do not tick
  explain: why green tests can hide a server that serves one request at a time, and how the test now catches it.
  **REVIEW STOP**
- [ ] P7.G5 Human review gate: concurrency numbers accepted. depends: P7.15–P7.16

#### 7F. Cache key completeness

- [ ] P7.17 [R3] The response-cache key has no corpus or index version, so a rebuilt index serves old answers. Add the index version to `cache_key` (and the semantic-cache scope) with a test that a changed index version misses. — `src/agent/adapters/response_cache.py`, `src/agent/adapters/semantic_cache.py`, `tests/agent/test_response_cache.py`. depends: P7.G1
  check: same question + new index version → miss; the test fails if the field is dropped from the key | commit: `P7.17: index version in cache key` | review: version read once at startup, not per request
- [ ] P7.18 (HUMAN) Reindex experiment: ask, confirm a cache hit, rebuild the poisoned index (`make poisoned`), ask again and watch it miss. — none. depends: P7.17
  do: show the cache hit/miss evidence from the log line both times | record: `results/hw04-audit/cache-key.md` | agent: do not tick
  explain: everything the answer depends on, and which of those is in the key today.
  **REVIEW STOP**
- [ ] P7.G6 Human review gate: key covers prompt, model, autonomy, tools, index. depends: P7.17–P7.18

#### 7G. A trace you can actually read

- [ ] P7.19 [R12] Guardrails are invisible: set `Trace.guardrails_ms` around the PII and injection checks, and log blocked requests (injection 4xx) as their own line with `stop=blocked`. — `src/agent/app/http/endpoints/ask.py`, `src/agent/adapters/structured_log.py`, `tests/agent/test_structured_log.py`. depends: P7.G1
  check: a blocked ask appends one line with `stop=blocked`; a normal ask has non-null `guardrails_ms` | commit: `P7.19: log guardrail stage and blocked requests` | review: masked question only
- [ ] P7.20 [R12] `python main.py trace --last` pretty-prints the newest `requests.jsonl` entry: stages with ms, tokens, cost, stop, flags. Read-only, no new store. — `main.py`, `src/agent/app/cli.py`, `tests/agent/test_cli.py`. depends: P7.19
  check: `python main.py trace --last` on a fixture log prints the stage table; `--help` shows the flag | commit: `P7.20: trace viewer command` | review: one screen of output, no new dependency
- [ ] P7.21 [R16] README `# Production`: short "Where to look" block — log files, `trace --last`, `GET /metrics`, and which question each answers. — `README.md`. depends: P7.20
  check: the block names `requests.jsonl`, `alerts.jsonl`, `trace --last`, `/metrics` | commit: `P7.21: readme where to look` | review: paths match `GATEWAY_LOG_DIR`
- [ ] P7.22 (HUMAN) Read one trace end to end: run a question that searches, reranks, calls a tool and answers, then explain each stage's ms out loud before looking at the code. — none. depends: P7.21
  do: use `trace --last` | record: the trace id and your stage-by-stage reading in `results/hw04-audit/trace.md` | agent: do not tick
  explain: where the time actually goes in one request, and which stage you would attack first.
  **REVIEW STOP**
- [ ] P7.G7 Human review gate: a stranger can find a request's story from the README alone. depends: P7.19–P7.22

#### 7H. Four signals that are really collected, and the alert

- [ ] P7.23 [R12] `errors.provider` is always 0 and an LLM outage returns 503 without a log line. Count provider 429 and 5xx (including the fallback attempt) and log the failed request. — `src/agent/adapters/llm_litellm.py` (count hook only), `src/agent/adapters/structured_log.py`, `tests/agent/test_golden_signals.py`. depends: P7.G1
  check: forced primary 429 then fallback failure → `errors.provider` ≥ 1 and one log line with `stop=provider_error` | commit: `P7.23: count provider errors` | review: adapter still imports no app code
- [ ] P7.24 [R12] Increment the guardrail block counter on every 4xx guard decision, and add the "I don't know" share (answers with no citation / abstain stop) to the snapshot. — `src/agent/adapters/structured_log.py`, `tests/agent/test_golden_signals.py`. depends: P7.23
  check: one blocked and one abstaining request move both numbers | commit: `P7.24: guard blocks and dont-know share` | review: abstain definition stated in the docstring
- [ ] P7.25 [R12] Saturation: job queue depth (pending + running from `job_store`) and the budget/limit numbers in `GET /metrics`, not only on each log line. — `src/agent/app/http/endpoints/` metrics route, `src/agent/adapters/job_store.py`, `tests/agent/test_api_metrics.py`. depends: P7.24
  check: `/metrics` returns four groups with queue depth and budget used; two queued jobs raise the depth | commit: `P7.25: queue depth and budget in metrics` | review: YAGNI — one snapshot handler, no dashboard
- [ ] P7.26 [R16] README `# Production`: table of signal → where to see it (`/metrics` field, log field, alert). Mentions `GET /metrics` for the first time. — `README.md`. depends: P7.25
  check: every row names a field that `/metrics` or `requests.jsonl` really has | commit: `P7.26: readme golden signals table` | review: four signals, no invented metric
- [ ] P7.27 (HUMAN) Provoke each signal and watch it move: `curl /metrics`, then burst past the rate limit, send an injection, force a provider failure, queue two jobs, ask something out of corpus; `curl /metrics` again. — none. depends: P7.26
  do: keep both snapshots side by side | record: `results/hw04-audit/metrics.md` | agent: do not tick
- [ ] P7.28 (HUMAN) Fire the key-budget alert by hand (code and test exist from P4.3/P4.4): drive one key to 80% of its daily budget and capture the `alert=key_budget_warning` line. — none. depends: P7.26
  do: lower `API_KEY_BUDGET_USD` locally rather than spending the real cap | record: log snippet or screenshot under `results/hw04-audit/` and linked from the README alert section | agent: do not tick
  explain: for each of the four signals, which number you would look at at 3 a.m., and what action the alert asks for.
  **REVIEW STOP**
- [ ] P7.G8 Human review gate: every documented signal observed moving. depends: P7.23–P7.28

#### 7I. Bench on real numbers

- [ ] P7.29 [R7] The bench trace is synthetic: `tokens_in=0`, cost $0. Take usage from the real trace (litellm usage on the reply) so tokens and cost are non-zero on a live run, and fail the aggregation when usage is missing instead of reporting $0. — `src/agent/app/api_bench.py`, `tests/agent/test_api_bench.py`. depends: P7.G1
  check: fixture with usage → non-zero cost; fixture without usage → explicit `usage missing` in the report, not 0 | commit: `P7.29: bench cost from real usage` | review: FakeLLM path still offline
- [ ] P7.30 [R7] Real TTFT and per-stage latency: measure first token on the streaming path and read search / rerank / model / tool ms from the trace instead of leaving them None. — `src/agent/app/api_bench.py`, `tests/agent/test_api_bench.py`. depends: P7.29
  check: fixture traces produce a TTFT number and four stage rows that sum to ≤ e2e | commit: `P7.30: bench ttft and stage breakdown` | review: TTFT = first content delta, as in P2.3
- [ ] P7.31 [R7] Several runs, not one: repeat the question set N times per cache mode, report the cold first request as its own row, and split p50/p99 for cache hits and misses. — `src/agent/app/api_bench.py`, `src/agent/app/api_bench_report.py`, tests beside them. depends: P7.30
  check: `--repeat 3` produces a cold row plus hit and miss percentile columns | commit: `P7.31: bench repeats, cold row, hit/miss split` | review: cold request shown, never averaged in
- [ ] P7.32 [R8] Cost per 1000 requests including query embeddings, rerank, and the judge, with the price-check date read from config (not a hardcoded string in the report). — `src/agent/app/config.py`, `src/agent/app/api_bench_report.py`, tests. depends: P7.31
  check: the report lists each cost component and a price date equal to the config value | commit: `P7.32: full cost per 1000 with price date` | review: zero components labelled zero, not hidden
- [ ] P7.33 [R8] Write the −30% plan: `REPORT.md` `# Production` lists the candidate steps with expected saving, which one was implemented (response cache), and the measured result. — `src/agent/app/api_bench_report.py` section or `REPORT.md`. depends: P7.32
  check: the plan names at least three candidates and marks the implemented one | commit: `P7.33: minus thirty percent plan` | review: claim backed by the bench table
- [ ] P7.34 (HUMAN, paid) Live run: `python main.py api-bench` on the ≥20-question set with repeats, then `python main.py agent-eval --tag hw04-after-cache --min-pass 0.50`; paste the before/after table with a cost column into `REPORT.md` `# Production`. — `REPORT.md`, `results/<tag>/`. depends: P7.33
  do: the cache-on and cache-off tags, then the eval after the cache change | record: tags, pass rate vs the 0.526 baseline, and cost per 1000 | agent: do not tick
  explain: the before/after numbers in your own words, and why the optimization is only accepted when the eval stayed green.
  **REVIEW STOP**
- [ ] P7.G9 Human review gate: bench numbers real, eval green after the cache step. depends: P7.29–P7.34

#### 7J. Pitfall checklist and handoff

- [ ] P7.35 (HUMAN) Walk the eight pitfalls from `tasks/hw04.md` as a table in `REPORT.md` `# Production`: CI only on your laptop, floors far below current, internal data in a public repo, masking only before the model, sync client in async, cache key from text only, optimization without evals, alert on everything or nothing. One row each with a command and the observed result in an evidence column. — `REPORT.md`. depends: P7.G1–P7.G9
  do: run the command for each row yourself; a row with no evidence stays open | record: the table, linking the files under `results/hw04-audit/` | agent: do not tick
- [ ] P7.36 (HUMAN) Handoff: push `hw04`, confirm the **Agent API** workflow is green on GitHub (it has never run), make the repo public or grant the lecturer access, and send one link. — none. depends: P7.35
  do: open the link in a private window before sending | record: the workflow run URL and the link in `REFLECTION_NOTES.md` | agent: do not tick
  explain: for each pitfall, the one command you would run in front of the lecturer to prove it does not apply.
  **REVIEW STOP**
- [ ] P7.G Human review gate: pitfall table complete with evidence; link verified from outside. depends: P7.1–P7.36

**Exit criteria**

- Fresh clone: both CI command sets green with no file built by hand.
- `pytest tests/agent -q` and `pytest tests/rag tests/rag_eval -q` green; raised floors in place; `evals/baseline.json` refreshed.
- `REPORT.md` `# Production` has real bench numbers, the full cost per 1000 with a price date, the −30% plan, the before/after table, and the pitfall table with evidence.
- README documents restart, where to look, the four signals, and the alert, and every trace field it names exists.
- Every `(HUMAN)` task has a file under `results/hw04-audit/` and a `REFLECTION_NOTES.md` line; every `P7.G*` gate signed by the human.

---

### Phase 7 speedrun (after 7D is committed)

Goal: finish the rest of P7 (7E–7J) with the least wall-clock time. Agent tasks run in parallel; the `(HUMAN)` experiments are batched into one sitting.

#### Phase A. Agent tasks (about 1–1.5 h, three parallel workers)

Each worker uses its own git worktree and branch off the 7D commit. Rules for every worker: test first, one commit per task with the task ID, do not tick boxes, run `pytest tests/agent -q` before handing off.

| Worker | Tasks | Files touched | Notes |
| --- | --- | --- | --- |
| W1 (chain) | P7.15 (7E) → P7.19, 20, 21 (7G) → P7.23, 24, 25, 26 (7H) | `ask.py`, `sessions.py`, `structured_log.py`, `llm_litellm.py`, `job_store.py`, `cli.py`, `main.py`, `README.md` | Sequential: shares `structured_log.py` and `test_golden_signals.py`. |
| W2 | P7.17 (7F) | `response_cache.py`, `semantic_cache.py` | Independent. |
| W3 | P7.29 → 30 → 31 → 32 → 33 (7I) | `api_bench.py`, `api_bench_report.py`, `config.py` | Independent. Offline fixtures only. |

Merge order: W2, then W3, then W1 (largest; resolve `README.md` conflicts last).

Cut candidates if time runs short: P7.31, P7.32, P7.24, P7.20. Keep P7.12–13 (PII), P7.17 (cache key), P7.23 and P7.28 (alert), P7.29 (real cost), P7.35.

#### Phase B. One human sitting (about 1.5–2 h)

After the merge, start `python main.py api` (or compose) once with the poisoned index built, and do all of these in one pass. Answer each task's `explain:` line out loud first.

1. P7.14 PII grep: API ask, CLI ask, one eval task; grep `evals/runs/`, Redis, `requests.jsonl`.
2. P7.16 load test: 20 concurrent asks, cache off, before and after P7.15 (use `git stash` or an earlier checkout for "before").
3. P7.18 reindex: ask twice and confirm the hit, run `make poisoned`, ask again and confirm the miss.
4. P7.22 read one trace with `trace --last`.
5. P7.27 signals: `/metrics` snapshot, then burst past the rate limit, send an injection, force a provider failure, queue two jobs, ask out of corpus; second snapshot.
6. P7.28 alert: lower `API_KEY_BUDGET_USD`, capture the `alert=key_budget_warning` line.

Write each result to its own file under `results/hw04-audit/` (`pii.md`, `concurrency.md`, `cache-key.md`, `trace.md`, `metrics.md`, alert snippet). Commands plus output only; no polish. These files double as evidence for P7.35. Then sign gates P7.G4–P7.G8 and add one `REFLECTION_NOTES.md` line each.

#### Phase C. Paid run and handoff (about 45 min)

1. P7.34: live `api-bench` with repeats, then `agent-eval --tag hw04-after-cache --min-pass 0.50`; paste the before/after table with the cost column into `REPORT.md` `# Production`. Run once.
2. P7.35: pitfall table. Reuse evidence from Phase B, the clean-clone dry run and the raised floors; do not re-run.
3. P7.36: push, confirm the Agent API workflow is green, grant access, check the link in a private window. Then sign P7.G.

#### Learning without slowing down

- Ask each worker for a three-line "what changed and why" note per task.
- Read one diff per block: `ask.py` (7E, 7G), `response_cache.py` (7F), `llm_litellm.py` (7H), `api_bench.py` (7I).
- Do not skip the Phase B experiments; they are where the system is learned.

---

### Phase 9. Stretch (after P5.G)

Redis **Semantic Cache** on the existing client, injected vectors, after P5.G. Exact **Response Cache** stays first. Default off until an embedder is attached. No domain port.

- [x] S9.1 Redis semantic cache adapter: vectors on the existing client, injected embedder, cosine threshold env unset by default, scope = `cache_key` without the question text. Same write rule as ask (stateless success, non-empty `stop=answer`). No domain port. — `src/agent/adapters/semantic_cache.py`, `tests/agent/test_semantic_cache.py`, `.env.example`. depends: P5.G
  check: `tests/agent/test_semantic_cache.py` — near vector hits; a far vector misses; another prompt version misses; errors and empty answers are not stored | commit: `S9.1: semantic cache adapter` | review: no Qdrant collection, no `src.rag`, no `index_hw03`, no `ANSWER_CACHE_*` or `.cache/answers.sqlite`
- [x] S9.2 After an exact miss in `POST /ask`, embed the masked question and look up. A hit returns early `AskResponse` with no `arun` and no charge. A successful `arun` writes the exact key and the vector. Stream inherits ask. Session ask uses a session+history scope; jobs and eval stay uncached. — `src/agent/app/http/endpoints/ask.py`, `tests/agent/test_api_semantic_cache.py`, `tests/agent/test_eval_uncached.py`. depends: S9.1
  check: `tests/agent/test_api_semantic_cache.py` — a paraphrase hits after the exact key misses; a session-history body still calls the model; an exact hit still skips the embed and `arun`. `tests/agent/test_eval_uncached.py` — the eval runner never mentions `semantic_cache` (the `response_cache` assert stays) | commit: `S9.2: wire semantic cache in ask` | review: not `api.py`, `sessions.py`, or `jobs.py`
- [x] S9.3 README note under `# Production` after **Response Cache**, plus one `REFLECTION_NOTES.md` line. — `README.md`, `REFLECTION_NOTES.md`. depends: S9.2
  check: note says default off until an embedder is attached, linear scan, masked question only, sessions/jobs/eval excluded, and that this is not the RAG SQLite cache | commit: `S9.3: document semantic cache stretch` | review: no edits above `# Agent / MCP`
- [x] S9.G Human review gate. depends: S9.1–S9.3

---

## 5. Risks

| Risk | Mitigation |
| --- | --- |
| Sync litellm inside `async def` | P1.2–P1.3, architecture review |
| Cache serves stale after prompt bump | P1.14 key includes prompt version + tool fingerprint |
| Thread pool exhaustion | Real `acall`/`achat`, findings table |
| MCP stdio per HTTP request | `MCP_URL` only in compose (P1.16, P1.24) |
| PII in Redis cache values | Mask before cache key/value (P3.2) |
| Job stuck `running` after crash | Documented in ADR P1.28; human runbook |
| Bench flakiness | Multiple runs; p50/p99; human live tag |

---

## 6. Final submission checklist (HW04)

- [ ] `docker compose up` or documented one command runs API + redis + mcp HTTP.
- [ ] Bearer auth, rate limit, budget, response cache demonstrated (tests + REPORT table).
- [ ] Guardrails: PII, injection 4xx, corpus flag, output check.
- [ ] Observability: structured logs, golden signals, budget alert test.
- [ ] Fallback 503/SSE error test; README diagram and threat model.
- [ ] `pytest tests/agent -q` and gateway CI workflow green without network.
- [ ] Keys only in `.env`; `git ls-files .env` empty.
- [ ] Atomic commits with task IDs; human signed every `REVIEW STOP` and phase gate.

---

## 7. Decisions log

| # | Topic | Decision |
| --- | --- | --- |
| 1 | Routes | `/ask`, `/ask/stream`, `/jobs/...`, `/sessions`, `/api-keys` as in section 3. Session history is SQLite. Keys are manageable via `/api-keys`. |
| 2 | Rate limit | 60 req / 60s / key default (`API_RATE_LIMIT`, `API_RATE_WINDOW_SECONDS`) |
| 3 | Key budget | $10/day/key default (`API_KEY_BUDGET_USD`); alert at 80% |
| 4 | Cache TTL | 86400s response cache; 7d job records |
| 5 | Async | Second protocols; sync CLI/eval unchanged |
| 6 | Jobs | Listing batch + shortlist compare; BackgroundTasks + Redis |
| 7 | −30% step | Redis exact **Response Cache** only on stateless success path |
| 8 | Stretch | Redis semantic cache, injected vectors, after P5.G. |
| 9 | REPORT | `api-bench` edits `# Production` in `REPORT.md` only; README via docs tasks |
| 10 | ADRs | Exactly two under `docs/adr/` |
| 11 | Phase 7 | Audit gaps close as pairs: one agent task, then one `(HUMAN)` experiment and a gate the agent never ticks. Paid commands (`rag-eval`, `api-bench`, `agent-eval`) stay human-run. Observability stops at `GET /metrics` plus the README table — no dashboard. |

**Remaining open questions:** none for implementers; route prefix and numeric defaults need human ack at P0.G.