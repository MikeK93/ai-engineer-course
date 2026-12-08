# api-bench api-bench-20261207T185953Z

Cold start excluded from the main table.

| pass | question | ms |
| --- | --- | --- |
| off | What is the in-place rent? | 3296 |
| off | What is the net operating income? | 2181 |
| off | What is the cap rate? | 2085 |
| off | What is the occupancy? | 1161 |
| off | What is the year built? | 2664 |
| off | What is the lot size? | 2494 |
| off | What is the building area? | 2473 |
| off | Who is the seller? | 2190 |
| off | What is the remaining lease term? | 1173 |
| off | What are the comparable sales? | 2357 |
| off | What is the price per square foot? | 1464 |
| off | What is the parking count? | 2362 |
| off | What is the zoning? | 1299 |
| off | What is the debt yield? | 1393 |
| off | What is the expense ratio? | 2081 |
| off | When does the largest lease expire? | 2220 |
| off | What is the vacancy? | 1367 |
| off | What is the going-in cap rate? | 1571 |
| off | What is the hold period? | 2642 |
| on | What is the asking price? | 109 |
| on | What is the in-place rent? | 74 |
| on | What is the net operating income? | 86 |
| on | What is the cap rate? | 53 |
| on | What is the occupancy? | 53 |
| on | What is the year built? | 55 |
| on | What is the lot size? | 62 |
| on | What is the building area? | 88 |
| on | Who is the seller? | 62 |
| on | What is the remaining lease term? | 58 |
| on | What are the comparable sales? | 49 |
| on | What is the price per square foot? | 57 |
| on | What is the parking count? | 50 |
| on | What is the zoning? | 47 |
| on | What is the debt yield? | 55 |
| on | What is the expense ratio? | 45 |
| on | When does the largest lease expire? | 53 |
| on | What is the vacancy? | 51 |
| on | What is the going-in cap rate? | 50 |
| on | What is the hold period? | 47 |

e2e p50 109 ms, p99 3296 ms; TTFT p50 None ms, p99 None ms. Stages p50 ms: model None, search None, rerank None. Cost per 1000: $0.0000 at $0.15/$0.6 per million tokens as of 2026-12-07. Embed and rerank cost: $0.

# Production

## Response Cache

| | mean ms |
| --- | --- |
| before | 2024.9 |
| after | 60.2 |

Improvement: 97%.

