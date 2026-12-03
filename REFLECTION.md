# Reflection (HW03)

Coding agents implemented most of HW03 under atomic plan tasks; I reviewed architecture, live CLI, and evals. “Pytest green” was not enough: I checked live `agent --ask`, MCP smokes, and first/final eval traces. Agents shipped structure quickly. I rewrote package placement, confirm UX, the poisoned corpus build, evidence wiring, and prompt versioning when the happy path lied.

## Episode 1 — MCP server outside the agent tree

**Asked.** An MCP server with `search_corpus` that the agent and other hosts (for example Cursor) can run without living inside the agent package.

**Did well.** Working stdio tool, tests-first, parallel task chunks, and the early package skeleton plus import-boundary tests (`cf9c42d`).

**Rewrote.** After review I rejected the first placement under `src/agent/adapters/`. The smell was architecture: a deployable MCP host must not sit inside the agent import graph. The server moved to `src/corpus_mcp/` and must not import `src.agent`.

**Verified.** Commit `07e4de7` (*Implement MCP server with search functionality and enforce import restrictions*); `src/corpus_mcp/`; `tests/corpus_mcp/test_imports.py`.

## Episode 2 — Confirm path and dishonest “green” tests

**Asked.** Side-effect tools only after human confirmation in code, not in the prompt.

**Did well.** Guard, autonomy, and ledger scaffolding that later held pause/resume and reusable confirm wiring.

**Rewrote.** When I ran `agent --ask` myself, confirm did not behave. The CLI path was stuck on hardcoded prompt **v1**, which lacked proper tool-schema / missing-field instructions and was not the latest on disk. I pushed naming cleanup, decorator/reusable pieces, **pause/resume** so CLI confirm actually works in the agent loop, and called out tests that claimed confirm worked without covering the real path.

**Verified.** `b49cca7` (pause/resume confirm), `d1e1c30` (default to latest prompt on disk); earlier wiring `edc007c` / `8860f27`; honesty note in `662cee1` and `REFLECTION_NOTES.md`.

## Episode 3 — Poisoned corpus: configurable sources, not one blended tree

**Asked.** Real docs plus injection/conflict/internal fixtures without rewriting HW02 `data/chunks.jsonl` or `index/`.

**Did well.** The P6.1 spike listed CLI gaps honestly; once multi-source was locked, `make poisoned` built the separate corpus.

**Rewrote.** I did not want a single chunks source that forced poisoned docs into the only pipeline. I changed the original plan so ingest/chunk **inputs** are configurable: combine original docs with separately stored poisoned fixtures, write to a **separate configurable out** (`data/poisoned/` artifacts + `index_hw03/`), leave HW02 untouched.

**Verified.** `97c38b0` (*P6.1-P6.6: poisoned multi-source corpus build without touching HW02 index*).

## Episode 4 — Injection first-run: never trust without a fixture smoke

**Asked.** An honest first full eval (`--tag first`), then fix real failures.

**Did well.** Pairing `index_hw03` with `data/poisoned/chunks.jsonl` (`index_paths_for` / `CORPUS_CHUNKS`) and a backend test that search returns the poisoned chunk id.

**Rewrote.** I had **suspected** unpaired index vs chunks, but still ran the full suite. `injection` failed with a tool `KeyError` because vectors pointed at poisoned ids while the server still loaded HW02 chunks. Lesson: **never trust** a full eval without an end-to-end fixture smoke that proves the poisoned doc is searchable as text.

**Verified.** `548dc1d` (`src/corpus_mcp/index_backend.py`, `tests/corpus_mcp/test_index_backend.py`); failure context in `REFLECTION_NOTES.md` (P7.8) and the first-run injection traces.

## Episode 5 — Evidence/critic: stop hardcoding `search_corpus`

**Asked.** Citation critic and untrusted wrapping for retrieval results.

**Did well.** Critic, one retry, and `Trace.unverified` landed quickly; each review pass cleaned up once I named the open/closed rule.

**Rewrote.** One arc: I kept rejecting hardcoding `search_corpus` in the loop, executor, MCP client, and `open_mcp_*` until evidence is declared via `provides_evidence` models and overlaid at the composition root (listed MCP tools ∩ local specs).

**Verified.** `a1077f8`; `src/agent/domain/evidence.py`, `src/agent/core/evidence.py`, and the wiring overlay in `src/agent/app/wiring.py`.

## Episode 6 — Prompt v7 on disk → land in v8

**Asked.** A prompt bump for first-eval failure modes (exact tool numeric text, clarifying asks, not-found marker).

**Did well.** The content of the change was right for those failure modes.

**Rewrote.** The agent created `prompts/agent/v7/` on disk mid-drop. I made it remove that and land the same content in **v8**. Rule: no mid-drop overwrite of a throwaway version, and no orphan prompt versions left on disk.

**Verified.** `548dc1d`; `prompts/agent/v8/`; `prompts/agent/CHANGELOG.md`; no `v7/` on disk; `test_v8_system_requires_exact_tool_digits_question_mark_and_not_found_marker`.
