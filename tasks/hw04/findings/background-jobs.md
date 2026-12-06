# Background jobs

Agreed 2026-12-06. The scored item is “Фонова задача зі статусом” (2 points): `202` with `job_id`, status on `GET /jobs/{id}`, and a written choice of `BackgroundTasks` vs a worker, including what a restart does to an in-flight job. The case does not name the work inside the job.

## Decision

Two CRE jobs, one mechanism. `BackgroundTasks` plus a Redis job record (status, progress, result, TTL). A process restart leaves a `running` job unfinished, because nothing remains to continue it. No arq/RQ worker for the scored deliverable.

A successful stateless item may be served from the response cache. `request_more_details` and `submit_offer` do not run unattended: the job status becomes `needs_confirm` and waits for confirm or deny.

## Listing batch

The scored job. A broker posts several independent questions or listing briefs. The API returns `202` immediately. Each item runs the Block 3 agent in order (`search_corpus`, `calculate`, `property_metrics`). Redis `processed` updates after each item. One item may finish with `error` while the job still reaches `done`.

## Shortlist compare

Same mechanism, CRE-shaped input: a fixed list of properties, and the same metrics on each (rent, area, and yield metrics the agent already has: NOI, cap rate, cash-on-cash, equity multiple, IRR). Progress and partial failure behave like the listing batch. This is a second use of the job, not a second queue.
