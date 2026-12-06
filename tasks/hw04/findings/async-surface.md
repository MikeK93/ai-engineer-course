# Async surface

FastAPI should call new async methods and leave the current sync methods for the CLI, eval, and tests. `achat` and `acall` belong on a second protocol, so the existing `isinstance` checks on `LlmPort` and `ToolPort` stay valid.

Two existing spots still have to change: `McpTools._elicit`, and the confirm callback it invokes.

## Why the tiers look like this

`asyncio.to_thread` is the right tool for synchronous file I/O and for a one-shot startup call into a legacy function. It is the wrong tool when an async client already exists, when the call must stream, when a worker would sit blocked for a whole turn or a human confirm, and when the work is CPU-bound or touches a sqlite connection.

Good use of `to_thread`:

- Blocking I/O with no async API: a sync library, or reading and writing local files, so the event loop does not stall.
- A legacy function bridged into asyncio without rewriting it.

Bad use of `to_thread`:

- CPU-bound work. The GIL still serializes Python bytecode. Another thread does not make encode or parsing faster. A process pool is the lever when that work has to leave the loop.
- Wrapping a client that already has an async API. `litellm.acompletion` and `redis.asyncio` scale better than a sync client on a worker thread.
- Sharing thread-unsafe objects across the loop and a worker. A sqlite connection has to stay on the thread that opened it.
- Short, frequent calls, or many long waits. The default thread pool is small. Each in-flight turn, tool call, or human confirm occupies one worker for the whole wait.

Tier meaning in the table:

| Tier | Meaning |
|---|---|
| MUST | Real async. A thread-pool wrapper is the wrong tool. |
| SHOULD | Real async before many turns run at once. A thread is a stopgap that stays occupied for the whole wait. |
| COULD | `to_thread` is appropriate. |
| MIGHT | Leave it synchronous. A thread does not help. |

## What that does to this agent

The request path today is synchronous. `LiteLlm.chat` blocks on `litellm.completion` until the full reply exists. `McpTools.call` blocks on `run_coroutine_threadsafe(...).result()`. `AgentLoop.run` holds the caller for the whole turn. There is no token stream and no HTTP confirm route.

Streaming, the shared MCP client, and a future Redis client are why the hot path is MUST rather than `to_thread(agent.run)`.

- LiteLLM already has `acompletion`. A pool thread blocks for the whole generation, and tokens cannot start until the reply is finished. Streaming needs `astream`, a loop that consumes deltas, and an SSE response.
- MCP is already async on its own thread. `acall` awaits that same future with `asyncio.wrap_future`. The `Client` stays on that thread. Moving the connection onto the FastAPI loop would run `_elicit` on the ASGI loop.
- Guard confirm and MCP elicit are different. Guard confirm returns `stop=confirm` before the tool runs and does not hold the MCP loop. `resume` continues that path. MCP elicit runs inside `call_tool` on the MCP loop. A sync wait in `_elicit` queues every other tool call behind it. `acall` does not fix that. The callback has to be awaited on the MCP loop. CLI and eval keep a sync `bool` callback. HTTP confirm completes a future from `POST /jobs/{id}/confirm`.
- The executor, retry, `FaultyTools`, and `_Routed` sit in front of those clients. Retry backoff is `time.sleep`. That sleep, and the tool wait, have to be awaits. The sync executor keeps `_call_with_timeout` and its daemon thread.
- Redis, a rate limit, and a response cache are not in the code yet. When added, they are per-request and `redis.asyncio` already exists. A sync client inside `to_thread` is the short-call case that fills the pool.
- Memory bookkeeping stays on the loop. It is a dict update. The current flush is `JsonMemoryStore` writing a JSON file, and `to_thread` is the right bridge for that, with a lock if one store is shared across requests. A later network database on the remember path uses its async driver. `to_thread` remains right only for a sync-only driver.
- Search and embed stay where they are. Encode is CPU-bound, and the sqlite embed cache is thread-unsafe to share. With MCP, that work runs in the corpus server process.
- `McpTools.start`, `close`, and `warm_up` run once during lifespan. One blocked thread at startup is a legacy bridge.

Leave these on the calling thread: `Clock.now`, `Guard.decide`, `check_limits`, CLI `input()`, the eval runner, ephemeral memory, and prompt loads inside `build_agent`.

## Table

| Tier | Symbol | Async form | Why |
|---|---|---|---|
| MUST | `LlmPort.chat` | `achat` on a second protocol | The loop has to await the client. A required method on the current protocol breaks the `isinstance` checks |
| MUST | `LiteLlm.chat` | `achat` via `litellm.acompletion` | LiteLLM already has an async client. A pool thread blocks for the whole generation, and tokens wait until the end |
| MUST | `LiteLlm.astream` (absent) | async iterator of deltas, then a final `LlmReply` | Tokens have to be awaited as they arrive |
| MUST | `AgentLoop._drive` | `_adrive` | This is where deltas are consumed. A thread around the whole drive stays occupied for every model call and tool call |
| MUST | `AgentLoop._drain` | `_adrain` | Awaits `acall`. A thread here stays occupied for the tool RTT |
| MUST | `AgentLoop.run` | `arun` | One in-flight turn per pool thread exhausts the default pool quickly |
| MUST | `AgentLoop.resume` | `aresume` | Same occupancy on the guard-confirm continue path |
| MUST | `AgentSession.run`, `AgentSession.resume` | `arun`, `aresume` | These are what FastAPI calls |
| MUST | `ToolPort.call` | `acall` on a second protocol | The async executor has to await a port |
| MUST | `McpTools.call` | `acall` = `asyncio.wrap_future` on the existing MCP-thread future | The client is already async. `.result()` blocks a second thread for the whole tool call. The `Client` stays on its own thread |
| MUST | `McpTools._elicit` | change the existing method: `await` the decision on the MCP loop | A thread per human confirm can sit for minutes and fill the pool. Other `call_tool` coroutines have to keep running on that loop |
| MUST | confirm callback / `set_confirm` | accept `bool` or an awaitable | CLI and eval keep a sync callback. HTTP confirm completes a future on the MCP loop |
| MUST | `POST /jobs/{id}/confirm` (absent) | new handler | Completes that future, or schedules `aresume` for guard confirm |
| MUST | SSE token stream (absent) | new response | Forwards deltas as they arrive |
| MUST | `Executor.execute`, `Executor.perform` | `aexecute`, `aperform` | These await `acall`. A thread wrapper cannot cancel the tool and stays blocked for the whole attempt |
| MUST | `Executor._run`, `Executor._attempt` | `_arun`, `_aattempt` | The per-call timeout has to be `asyncio.wait_for` around `acall` |
| MUST | `_call_with_timeout` | leave it on the sync executor only | The async timeout is `wait_for`, which can cancel the MCP future. The sync path keeps its daemon thread |
| MUST | `retry_call`, `RetryPolicy.pause` | `aretry_call`, `apause` via `asyncio.sleep` | Backoff is `time.sleep` of about 0.5–1.25s. That sleep must not occupy a worker |
| MUST | `FaultyTools.call` | `acall` | On every run, in front of MCP. The timeout fault sleeps; that sleep is `asyncio.sleep`, then it awaits `inner.acall` |
| MUST | `_Routed.call` | `acall` | The branch that reaches `McpTools.acall` |
| MUST | Redis, rate limit, response cache, job store (absent) | `redis.asyncio` when you add them | Per-request commands are short and frequent. A sync client inside `to_thread` is the case that exhausts the pool |
| SHOULD | cancel on disconnect (absent) | cancel the MCP future and the in-flight `acompletion` | A native task can be cancelled when the client drops. A pool thread running the turn cannot |
| SHOULD | `_fixed_rag_docs` | `acall` when the flag is on | Off by default. When on, that search is an MCP call and can wait up to 300s. That wait has to be `acall` |
| SHOULD | future durable `MemoryStore.save` (absent) | async driver when the product has one | On the remember path, a network database uses its async client. `to_thread` remains right only for a sync-only driver |
| COULD | `JsonMemoryStore.load`, `save` | `asyncio.to_thread` | Sync file I/O with no async API. Take a lock if one store is shared across requests; the dict and the file are shared mutable state |
| COULD | `MemoryStorePort.load`, `save` | `to_thread` behind the port, or `asave` later | The seam `Memory` already uses. The ephemeral store does no I/O |
| COULD | `Memory.remember` flush, `_DetailsRequest` file writes, JSONL ledgers, server audit | `asyncio.to_thread` on the write | The dict update in `remember` stays on the loop. The wait is the file flush. Server write tools are already `async def` and can hand the append to a thread |
| COULD | `load_critic_messages` | one `to_thread` at startup, then cache | Two small prompt files, once per process |
| COULD | `open_mcp`, `_warm_mcp` | `to_thread` during lifespan | Process startup, once |
| COULD | `McpTools.start`, `close`, `warm_up` | `to_thread`, or `astart` / `aclose` / `awarm_up` if you prefer | Handshake and warm-up run once. A single blocked thread at startup is a legacy bridge. Warm-up can wait on search for minutes, still outside the request path |
| MIGHT | `Memory.remember` bookkeeping | leave on the loop | Dict update only. A thread adds scheduling cost and does not make it faster |
| MIGHT | `LocalTools` `calculate`, `property_metrics` | leave on the loop | Short CPU. The GIL means another thread does not run it in parallel |
| MIGHT | `CorpusIndex.search`, `search_corpus`, `Retriever.search`, `Embedder.embed_query`, `search_corpus_tool` | leave where they are | Encode is CPU-bound. The sqlite embed cache has to stay on the thread that opened it. With MCP this runs in the server process; a process pool is the lever if that server loop must stay responsive during encode |
| MIGHT | `write_trace` | `to_thread` only if a job writes traces | Eval file write, once per task, off the HTTP path |
| MIGHT | `complete`, `complete_rag` | same rule as `LiteLlm.chat` if a gateway ever calls them | Sync `litellm.completion` on the RAG eval path. The RAG answer cache is sqlite, so it stays on one thread |
