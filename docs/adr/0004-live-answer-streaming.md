# Stream read-only answers as drafts with live tool progress

Accepted design; implementation pending. Upgrade `POST /ask/stream` and `POST /sessions/{session_id}/ask` in place to stream live progress and provisional answer text. Buffering until the citation critic finishes would preserve a simpler client contract but would still hide generation latency. Draft replacement makes that trade-off explicit while preserving the critic's retry and unverified outcome. This replaces the playback decision in [HW04 Q5](../../tasks/hw04/OPEN-QUESTIONS.md).

## Phase 1 — Provider adapter

- Extend `LiteLlm.astream` to yield live text deltas and assemble interleaved tool-call fragments by index into the final `LlmReply`. Never dispatch incomplete arguments. Preserve usage accounting and explicitly close the upstream stream on cancellation.
- Preserve provider fallback before attempt output is visible. A failure after visible output must not silently restart and append a second answer.
- Verify with a gated adapter test: the first delta arrives before completion; interleaved calls and usage assemble correctly; a late failure does not duplicate text.

## Phase 2 — Agent loop

- Stream every model turn. Emit tool start before awaiting execution and a safe tool outcome afterward, without requiring any text before the first tool call. Use the existing guard, limits, and tool execution behavior. Public progress does not include raw arguments or tool output.
- Emit answer deltas as drafts and explicitly clear superseded drafts on tool calls or citation-critic retries. The terminal result remains authoritative. If the critic still flags the second attempt, retain the final answer and its `unverified` status.
- Keep non-streaming `Trace` callers and existing write approvals unchanged. MCP tools can return one complete result; MCP server changes and in-tool progress are out of scope.

## Phase 3 — Gateway and clients

- Upgrade both SSE routes together and migrate all streaming callers, tests, and evals. Keep `POST /ask` JSON unchanged. Omitted SSE autonomy defaults to `read_only`; reject explicit `confirm` and `auto` before opening the stream.
- Define the event contract for draft deltas, draft clearing, tool progress, completion, and errors. Keep admission failures as HTTP errors before the stream opens; emit a terminal SSE error for failures after it opens. Preserve auth, guardrails, rate limits, and budget accounting.
- Admit one active turn per server-managed session; reject concurrent turns with a retryable HTTP conflict, including across gateway workers. Commit the final answer and its verification status before `done`. On disconnect, cancel upstream and discard the draft; no resume or event replay. A disconnect after commit does not undo a completed turn.
- Use versioned cache entries with answer status and preserve existing cache scoping. Ignore legacy text-only entries; cache only completed, unflagged results. Label cache hits as cached completions, not live token streams.

## Release checks

- Over real HTTP (and the deployed ingress, if present), observe tool progress while the tool is blocked and a draft delta while the provider is still generating. Track first progress and gateway TTFT separately from provider first-delta latency; exclude cached completions from live TTFT.
- Disconnect mid-generation and mid-MCP call. Verify local cleanup and session-slot release; verify separately whether remote tool work stops. Test draft clearing, final unverified status, late failures, concurrent-session rejection, cache-hit labeling, and no partial session or cache commits.
