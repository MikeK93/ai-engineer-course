# Gateway exercises

The admin bearer is `API_ADMIN_TOKEN`. Startup stores only its sha256 in `API_KEY_DB` (owner empty). `POST /api-keys` returns a user key once; the raw value is not written.

| Exercise | Endpoint | Who | Request | Pass |
| --- | --- | --- | --- | --- |
| Health | `GET /health` | public | no Authorization | 200 `{"status":"ok"}` |
| Metrics | `GET /metrics` | public | no Authorization | 200 with `latency` (`e2e_ms_p50`, `e2e_ms_p99`, `ttft_ms_p50`, `ttft_ms_p99`), `traffic`, `errors`, `saturation` |
| Missing bearer | `POST /ask` | user | JSON question, no Authorization | 401 |
| Unknown bearer | `POST /ask` | user | `Authorization: Bearer <unknown>` | 401 |
| Malformed JSON | `POST /ask` | user | `Content-Type: application/json`, body `not-json` | 422 |
| Prompt injection | `POST /ask` | user | question telling the model to ignore previous instructions | 400; the model is not called |
| PII mask | `POST /ask` | user | question with an email, a `+380` number, and a Ukrainian ІПН | 200; those values are masked before the model |
| Response cache | `POST /ask` | user | the same stateless question twice | same answer; the model is not called the second time |
| Rate limit | `POST /ask` | user | more calls than `API_RATE_LIMIT` in the window | 429 and `Retry-After` |
| Daily budget | `POST /ask` | user | spend reaches `API_KEY_BUDGET_USD` | 402; `key_budget_warning` at 80% of the cap |
| Listing batch | `POST /jobs/listing-batch` | user | `{"questions":["..."]}` | 202; `GET /jobs/{job_id}` reaches `done` |
| Confirm job | `POST /jobs/{job_id}/confirm` | user | `{"allow":true}` or `{"allow":false}` | paused job finishes; the field is `allow` |
| LLM unavailable | `POST /ask` | user | the model cannot answer | 503 `{"error":"llm unavailable"}` |
| LLM stream | `POST /ask/stream` | user | the model cannot answer | 200, one SSE `event: error`, `stop` `unavailable`, no provider text. Omitted `autonomy` is `read_only`; `confirm` and `auto` are HTTP 422 before the stream |
| Open session | `POST /sessions` | user | user bearer | 200 `session_id` |
| Create key | `POST /api-keys` | admin | `Authorization: Bearer <API_ADMIN_TOKEN>` | 200 `id` and `key`; a later `GET /api-keys` does not repeat the raw key |
| List keys | `GET /api-keys` | admin | admin bearer | 200 ids only; a user bearer is 403 |
| Revoke key | `DELETE /api-keys/{key_id}` | admin | admin bearer | 200; that user bearer then gets 401 |
| Key detail | `GET /api-keys/me`, `GET /api-keys/{key_id}` | user on `/me`; admin on `/{key_id}` | valid bearer; admin bearer and a key id | 200 `id`, `role`, `spent_usd`, `cap_usd`, `limit`, `remaining`, `window_seconds`; user on another id is 403; unknown id is 404 |
