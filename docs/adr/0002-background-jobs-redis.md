# ADR 0002: BackgroundTasks and Redis jobs

## Status

Superseded by [ADR 0003](0003-durable-job-worker.md).

## Context

Listing batch and shortlist compare are long enough to return HTTP 202, and a side effect has to wait for confirm. The scored path does not add a separate worker.

## Decision

One mechanism for both jobs: FastAPI `BackgroundTasks` and a Redis record (`pending`, `running`, `needs_confirm`, `done`, `error`) with a 7-day TTL. There is no arq or RQ worker.

Findings: [background jobs](../../tasks/hw04/findings/background-jobs.md).

## Consequences

A process restart leaves a `running` or `needs_confirm` job in that status. The record is not resumed, because the in-memory session is gone and no worker polls Redis. `GET /jobs/{id}` shows the stuck status until the TTL expires.
