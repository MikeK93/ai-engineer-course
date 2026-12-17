# stream-ttft hw04-stream-ttft

This run is not the live measurement. The client read the body through urllib, which held events until they shared one clock, so `tool_start_ms` equals `ttft_ms`. Use [`hw04-stream-ttft-live`](../hw04-stream-ttft-live/REPORT.md).

Client timings for live `POST /ask/stream` at `http://127.0.0.1:8001`.
Model: `openrouter/openai/gpt-4o-mini`.

Gateway TTFT is milliseconds from sending the HTTP request to the first client-visible `draft_delta`.
First tool progress is milliseconds to the first client-visible `tool_start`. It is not TTFT.
Provider first-delta is `trace.ttft_ms` from the gateway request log: time from the start of the model call that emitted text to that first content chunk. The SSE `done` event does not carry it.
A cache hit is one `done` with `cached: true` and no `draft_delta`. Those rows are excluded from live TTFT.

Requests: 4. Cache hits excluded from live TTFT: 1.

| question | role | cached | ttft_ms | tool_start_ms | provider_first_delta_ms | stop |
| --- | --- | --- | --- | --- | --- | --- |
| What is the asking price of 1028 Johnson Street in Kingston? | cold | false | 8466 | 8466 | 891 | answer |
| What current NOI does the Lund Pointe memorandum state for 3300 Valentine Ln SE? | cold | false | 10281 | 10281 | 1031 | answer |
| What land price per square foot does the memorandum state for 9850 East Girard Avenue in Denver? | cold | false | 6151 | 6151 | 937 | answer |
| What is the asking price of 1028 Johnson Street in Kingston? | repeat | true | unavailable | unavailable | unavailable | answer |

## Live TTFT

median 8466 ms (n=3). Values: 8466, 10281, 6151. Cache hits excluded.

## First tool progress

median 8466 ms (n=3). Values: 8466, 10281, 6151. Not TTFT. Cache hits excluded.

## Provider first-delta

median 937 ms (n=3). Values: 891, 1031, 937. Server log `trace.ttft_ms` only. Unavailable when that field was not written.
