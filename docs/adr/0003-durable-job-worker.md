# ADR 0003: Durable job worker (arq)

## Status

Accepted. Supersedes [ADR 0002](0002-background-jobs-redis.md).

## Context

Listing batch, shortlist compare, and side-effect confirm must survive an API process restart. ADR 0002 kept status in Redis but ran work in FastAPI `BackgroundTasks` and parked the paused agent in process memory, so a reload left jobs stuck and `POST /jobs/{id}/confirm` returned 404.

## Decision

- Redis still holds the job record (`pending`, `running`, `needs_confirm`, `done`, `error`), including `questions`, per-item `result`, a serializable `LoopCheckpoint`, `pending_tool`, `decision`, and `effect_started`.
- An arq worker (`python main.py job-worker`) runs and resumes jobs. The API only creates the record and enqueues `run:{id}` or `resume:{id}`. Confirm returns 202 while status stays `needs_confirm` until the worker finishes.
- Tests use `InlineJobQueue` (run before the handler returns). Production uses `ArqJobQueue`. A Redis lock `job:{id}:lock` stops two workers on the same id.
- Allow sets `effect_started` before the tool runs; a retry that sees the flag and a job that is not `done` becomes `error` instead of a second side effect.

## Consequences

Killing the API leaves the worker running. Killing the worker leaves Redis at the last saved index; a new worker retries from there. Confirm works after both come back because the checkpoint is in Redis. A crash after `effect_started` becomes `error`, not a second `submit_offer`. The API and worker each open Redis, LLM, and MCP; prefer `MCP_URL` so they share the HTTP MCP server.
