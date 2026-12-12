# HW04 open questions (grilling frontier)

Answer these before any implementing agent starts code. Saying **yes** to a question accepts the recommended answer. The step plan will be written only after these answers are settled.

Spec: `tasks/hw04.md`. Lecturer practice: lessons 15–17. Existing layers: `AGENTS.md`.

---

❓ **Q1** - **Gateway package location**: Put FastAPI composition under `src/agent/app/` (e.g. `api.py`, `deps.py`) and Redis/cache/rate-limit helpers under `src/agent/adapters/`, extending `tests/agent/test_architecture.py` only if needed — **not** a new top-level `src/gateway/` outside the layer scan?

➡️ Yes. `app` is already the composition root; a parallel package would dodge the architecture test and fight AGENTS.md.

---

❓ **Q2** - **Async boundary**: Keep `AgentLoop` / `LlmPort.chat` sync. In FastAPI `async def` handlers, run the loop via `asyncio.to_thread` (or equivalent). Put one async Redis client (and optional `httpx.AsyncClient`) in lifespan. Do **not** rewrite core to async for HW04?

➡️ Yes. Spec forbids sync SDK *inside* async handlers blocking the event loop; to_thread satisfies that without a core rewrite. True `acompletion` stays optional for SSE (Q5).

---

❓ **Q3** - **Background jobs**: Use FastAPI `BackgroundTasks` + Redis job records (status/result TTL). Document that in-flight work is lost on process restart. Skip a separate arq/RQ worker for the scored deliverable?

➡️ Yes. Case asks you to choose and explain; worker is stretch if time remains after Phase 4.

---

❓ **Q4** - **Observability backend**: Ship structured JSON logs / files with a shared `trace_id`, stages, tokens, and cost (extend existing `Trace` + gateway metrics). Defer Langfuse/LangSmith/OTel SaaS unless time left?

➡️ Yes. Case allows “own JSON log”; fits `evals/runs/` and offline CI.

---

❓ **Q5** - **SSE strategy**: Minimum score path = stream the final answer in chunks (or word-ish splits) after the sync run finishes, still as SSE (`token` / `done` / `error`). Real token TTFT via `litellm.acompletion` streaming adapter is a **stretch** task after JSON + jobs work?

➡️ Yes. True streaming needs an async LLM path and changes how tools interleave; chunked SSE still meets “stream through SSE” and keeps the gate small. Bench TTFT then measures first SSE event.

---

❓ **Q6** - **Confirm over HTTP**: Represent side-effect pauses as a **Job** status `needs_confirm` with `POST /jobs/{id}/confirm` (or deny) that calls `AgentSession.resume`. Default API autonomy remains `confirm` (not `auto`). MCP elicitation callback for server-owned writes uses the same decision channel when the job is waiting?

➡️ Yes. Reuses existing `resume`; no stdin in the API process.

---

❓ **Q7** - **Response Cache policy**: Cache only successful `stop=answer` results for **stateless** asks (empty session / no memory write / no side-effect tools invoked). Cache key = sha256(normalized question + model + prompt version + autonomy + tool-set fingerprint). Never cache errors, `needs_confirm`, or multi-turn session replies. Document in README what must not be cached?

➡️ Yes. Matches case “explain what you must not cache” and avoids ticket/offer / memory poisoning via cache.

---

❓ **Q8** - **Docs style**: Append `# HW04 / Production` sections to existing `README.md` and `REPORT.md` (0 deleted lines above prior headings), same as HW03?

➡️ Yes. AGENTS.md already forbids rewriting older README/REPORT sections.

---

❓ **Q9** - **MCP under compose**: Compose runs `api` + `redis` + `mcp` (HTTP). API uses `MCP_URL` only — never spawn stdio MCP per request. Local `make run` CLI may keep today’s stdio fallback?

➡️ Yes. AGENTS.md already prefers `MCP_URL` / `open_mcp_http`; concurrent API + stdio spawn is a known failure mode.

---

❓ **Q10** - **CI split**: New `.github/workflows/api.yml` (or `agent-api.yml`) runs offline gateway + agent unit tests with FakeLLM + fakeredis / Redis service — no live model. Existing `evals.yml` RAG job stays as-is (may still use secrets)?

➡️ Yes. Case requires CI tests that do not hit the network for the API layer.

---

**After answers:** the step plan will be written only after these answers are settled. Optionally write ADRs under `docs/adr/` for Q1–Q3 if the human wants them recorded.
