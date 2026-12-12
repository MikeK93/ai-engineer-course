# P7.16 concurrency

Human report: 20 concurrent asks, then `GET /metrics`. The ask command was not pasted. This is the metrics body they reported.

```json
{"latency":{"e2e_ms_avg":52840.68612857248,"e2e_ms_p50":60014.049499994144,"e2e_ms_p99":60631.67040000553,"ttft_ms_avg":null,"ttft_ms_p50":null,"ttft_ms_p99":null},"traffic":{"requests":21,"dont_know":1,"dont_know_share":0.047619047619047616},"errors":{"rate_limit":0,"guard_block":0,"provider":0},"saturation":{"queue_depth":0,"rate_limit":60,"budget_cap_usd":10.0,"budget_used_usd":0.01476075,"budget_used_fraction":0.0014760749999999999}}
```

`latency.ttft_ms_*` is null. This ask path does not stream, so a null TTFT is expected.

No before snapshot. The server had no `semantic_embed`, so there is no before/after pair for the embed move. These live p50/p99 numbers do not prove the embed runs off the event loop.

The check that fails if the embed stays on the loop is `pytest tests/agent/test_api_concurrency.py`. That pytest output is not in this note.
