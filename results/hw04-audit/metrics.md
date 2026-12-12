# P7.27 signals — PARTIAL

No before/after `/metrics` pair was captured. This file does not invent a second snapshot.

## Observed

Jobs stayed `pending` until `make job-worker`. There is no list-jobs API. `GET /jobs/{id}` returned `done` with clarifying answers:

```json
{"id":"05d042e58971407bb6583d3d5933a808","kind":"listing-batch","status":"done","processed":2,"total":2,"result":[{"stop":"answer","answer":"Could you please provide the net operating income (NOI) and the price of the property for which you want to calculate the cap rate?"},{"stop":"answer","answer":"Could you please specify which property you are asking about for the occupancy information?"}],"error":null,"pending_tool":null,"decision":null}
```

`errors.rate_limit`, `errors.guard_block`, and `saturation.queue_depth` were not shown moving.

## Still missing for a full P7.27

Stop the job worker first. `queue_depth` counts pending and running jobs; a running worker takes them off the queue.

Then, with both `/metrics` bodies saved:

1. `GET /metrics` (before).
2. Burst past the rate limit.
3. Send an injection.
4. Queue two `listing-batch` jobs while the worker is stopped.
5. Ask something outside the corpus.
6. `GET /metrics` (after).

The plan also includes a provider 429/5xx so `errors.provider` moves. That was not run either.
