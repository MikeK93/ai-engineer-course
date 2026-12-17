# stream-ttft hw04-stream-ttft-live

Client timings for live `POST /ask/stream` at `http://127.0.0.1:8001`.
Model: `openrouter/openai/gpt-4o-mini`.

Gateway TTFT is milliseconds from sending the HTTP request to the first client-visible `draft_delta`.
First tool progress is milliseconds to the first client-visible `tool_start`. It is not TTFT.
Provider first-delta is `trace.ttft_ms` from the gateway request log: time from the start of the model call that emitted text to that first content chunk. The SSE `done` event does not carry it.
A cache hit is one `done` with `cached: true` and no `draft_delta`. Those rows are excluded from live TTFT.

Requests: 4. Cache hits excluded from live TTFT: 1.

| question | role | cached | ttft_ms | tool_start_ms | provider_first_delta_ms | stop |
| --- | --- | --- | --- | --- | --- | --- |
| What monthly lease rate does the industrial brochure state as Lease Rate/Mo for the 2,702 SF space? | cold | false | 5015 | 2045 | 842 | answer |
| What building size in square feet is listed for 5301 E 39th Ave in Denver? | cold | false | 4939 | 1238 | 765 | answer |
| What lease rate per square foot per month is listed for 600 Coolidge Dr in Folsom? | cold | false | 5701 | 1352 | 953 | answer |
| What monthly lease rate does the industrial brochure state as Lease Rate/Mo for the 2,702 SF space? | repeat | true | unavailable | unavailable | unavailable | answer |

## Live TTFT

median 5015 ms (n=3). Values: 5015, 4939, 5701. Cache hits excluded.

## First tool progress

median 1352 ms (n=3). Values: 2045, 1238, 1352. Not TTFT. Cache hits excluded.

## Provider first-delta

median 842 ms (n=3). Values: 842, 765, 953. Server log `trace.ttft_ms` only. Unavailable when that field was not written.
