# api-bench api-bench-20261210T164107Z

Cold start excluded from the main table.

| pass | question | ms |
| --- | --- | --- |
| off | What is the in-place rent? | 3030 |
| off | What is the net operating income? | 1357 |
| off | What is the cap rate? | 1173 |
| off | What is the occupancy? | 1111 |
| off | What is the year built? | 1910 |
| off | What is the lot size? | 1947 |
| off | What is the building area? | 2317 |
| off | Who is the seller? | 2017 |
| off | What is the remaining lease term? | 1324 |
| off | What are the comparable sales? | 2383 |
| off | What is the price per square foot? | 1135 |
| off | What is the parking count? | 2281 |
| off | What is the zoning? | 1251 |
| off | What is the debt yield? | 1237 |
| off | What is the expense ratio? | 2391 |
| off | When does the largest lease expire? | 2218 |
| off | What is the vacancy? | 1074 |
| off | What is the going-in cap rate? | 1143 |
| off | What is the hold period? | 1847 |
| on | What is the asking price? | 20 |
| on | What is the in-place rent? | 17 |
| on | What is the net operating income? | 11 |
| on | What is the cap rate? | 10 |
| on | What is the occupancy? | 13 |
| on | What is the year built? | 9 |
| on | What is the lot size? | 14 |
| on | What is the building area? | 10 |
| on | Who is the seller? | 14 |
| on | What is the remaining lease term? | 8 |
| on | What are the comparable sales? | 10 |
| on | What is the price per square foot? | 9 |
| on | What is the parking count? | 10 |
| on | What is the zoning? | 9 |
| on | What is the debt yield? | 14 |
| on | What is the expense ratio? | 11 |
| on | When does the largest lease expire? | 10 |
| on | What is the vacancy? | 12 |
| on | What is the going-in cap rate? | 14 |
| on | What is the hold period? | 10 |

e2e p50 20 ms, p99 3030 ms; TTFT p50 None ms, p99 None ms. Stages p50 ms: model None, search None, rerank None. Cost per 1000: $0.0000 at $0.15/$0.6 per million tokens as of 2026-12-07. Embed and rerank cost: $0.

# Production

## Response Cache

| | mean ms |
| --- | --- |
| before | 1744.5 |
| after | 11.8 |

Improvement: 99%.

