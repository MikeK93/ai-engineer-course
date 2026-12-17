# stream-ttft pitch-stream-ttft

Client timings for live `POST /ask/stream` at `http://127.0.0.1:8000`.
Model: `openrouter/openai/gpt-4o-mini`.

Gateway TTFT is milliseconds from sending the HTTP request to the first client-visible `draft_delta`.
First tool progress is milliseconds to the first client-visible `tool_start`. It is not TTFT.
Provider first-delta is `trace.ttft_ms` from the gateway request log: time from the start of the model call that emitted text to that first content chunk. The SSE `done` event does not carry it.
A cache hit is one `done` with `cached: true` and no `draft_delta`. Those rows are excluded from live TTFT.

Requests: 4. Cache hits excluded from live TTFT: 0.

| question | role | cached | ttft_ms | tool_start_ms | provider_first_delta_ms | stop |
| --- | --- | --- | --- | --- | --- | --- |
| What monthly lease rate does the industrial brochure state as Lease Rate/Mo for the 2,702 SF space? | cold | false | unavailable | unavailable | unavailable | http 403 |
| What building size in square feet is listed for 5301 E 39th Ave in Denver? | cold | false | unavailable | unavailable | unavailable | http 403 |
| What lease rate per square foot per month is listed for 600 Coolidge Dr in Folsom? | cold | false | unavailable | unavailable | unavailable | http 403 |
| What monthly lease rate does the industrial brochure state as Lease Rate/Mo for the 2,702 SF space? | repeat | false | unavailable | unavailable | unavailable | http 403 |

## Live TTFT

unavailable. Cache hits excluded.

## First tool progress

unavailable. Not TTFT. Cache hits excluded.

## Provider first-delta

unavailable. Server log `trace.ttft_ms` only. Unavailable when that field was not written.
