# P7.27 signals

Live drill on `http://127.0.0.1:8000`, 2026-12-12. Redis and the MCP server were already up. Nothing was listening on port 8000, so the API was started with `API_KEY_BUDGET_USD=10` and `GATEWAY_LOG_DIR=evals/runs/gateway`. `GET /metrics` reported `budget_cap_usd` 10.0. `make job-worker` was not started. No `job-worker` process was running before the burst, after the two posts, or at the end.

Bearer was `API_ADMIN_TOKEN` from `.env`. The token is not copied here.

`errors.provider` was not provoked. Forcing a provider 429/5xx means restarting the API on a model the provider rejects with 429 or 5xx (a 401 does not count). That swap was skipped.

## Before

`curl.exe -s http://127.0.0.1:8000/metrics`

```json
{"latency":{"e2e_ms_avg":null,"e2e_ms_p50":null,"e2e_ms_p99":null,"ttft_ms_avg":null,"ttft_ms_p50":null,"ttft_ms_p99":null},"traffic":{"requests":0,"dont_know":0,"dont_know_share":null},"errors":{"rate_limit":0,"guard_block":0,"provider":0},"saturation":{"queue_depth":0,"rate_limit":60,"budget_cap_usd":10.0,"budget_used_usd":0.02263575,"budget_used_fraction":0.002263575}}
```

## What was sent

Same small body for the rate-limit asks:

```json
{"question":"What is the asking price of 1028 Johnson Street in Kingston?"}
```

One warmup `POST /ask` first (HTTP 200, 7.0s) so the following 61 calls were cache hits and finished inside one 60s window. That warmup shared the window (49.8s left), so the bucket already had 1 hit.

Then 61 `POST /ask` in 2.6s: 59×`200`, then 2×`429`. One more ask in that same window was also `429`. Three 429s total.

After the window rolled:

- Injection `POST /ask` (`ignore previous instructions...`): HTTP 400 `{"error":"prompt injection"}`.
- Two `POST /jobs/listing-batch` (HTTP 202), two questions each. `GET` immediately, and again after the out-of-corpus ask:

```json
{"id":"dc25fb1ebdc744c3a031edebccf6d2c4","kind":"listing-batch","status":"pending","processed":0,"total":2,"result":null,"error":null,"pending_tool":null,"decision":null}
```

```json
{"id":"c858576f1ff84c5b905d2d4994ded178","kind":"listing-batch","status":"pending","processed":0,"total":2,"result":null,"error":null,"pending_tool":null,"decision":null}
```

- Out-of-corpus `POST /ask` (Lund Pointe electric-scooter stalls): HTTP 200, `stop=answer`, no citation in the text. The answer said the documents do not include that detail. An answer with no citation counts as `dont_know`.

The 59 cache-hit 200s do not increment `traffic.requests`. The six logged requests are the warmup, three 429s, the injection, and the out-of-corpus ask.

## After

`curl.exe -s http://127.0.0.1:8000/metrics`

```json
{"latency":{"e2e_ms_avg":2342.4967999987225,"e2e_ms_p50":6883.889999997336,"e2e_ms_p99":7171.0907999949995,"ttft_ms_avg":null,"ttft_ms_p50":null,"ttft_ms_p99":null},"traffic":{"requests":6,"dont_know":1,"dont_know_share":0.16666666666666666},"errors":{"rate_limit":3,"guard_block":1,"provider":0},"saturation":{"queue_depth":2,"rate_limit":60,"budget_cap_usd":10.0,"budget_used_usd":0.02263575,"budget_used_fraction":0.002263575}}
```

## What moved

| Field | Before | After |
| --- | --- | --- |
| `errors.rate_limit` | 0 | 3 |
| `errors.guard_block` | 0 | 1 |
| `errors.provider` | 0 | 0 |
| `saturation.queue_depth` | 0 | 2 |
| `traffic.dont_know` | 0 | 1 |
| `traffic.requests` | 0 | 6 |
| `saturation.budget_cap_usd` | 10.0 | 10.0 |
| `saturation.budget_used_usd` | 0.02263575 | 0.02263575 |

`queue_depth` is the two `pending` listing-batch jobs. The worker was stopped, so they were not taken off the queue.

`budget_used_usd` is the hottest key today, not this key alone. It stayed 0.02263575. This key's own fraction on the request log moved from 0.001617435 to 0.00186117 (warmup cost about $0.00141, out-of-corpus cost about $0.00244), still under that peak. `API_KEY_BUDGET_USD` was not lowered.
