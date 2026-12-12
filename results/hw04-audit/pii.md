# P7.14 PII grep (partial manual run, human signed)

Human signed this partial run: one API ask that included a phone, and a check of local Redis. CLI, eval, and an ІПН ask were not part of it.

## Gateway log

`evals/runs/gateway/log_20261211T224726Z.json`

The request log name is `log_<UTC>.json`. This file is one JSON line.

Trace `548073f4cb1d4dee99453399ce968e01`. `stop=answer`. `trace.markers` is `[]`. Stages: model `llm`, tool `remember`, model `llm`.

Question: `Remember that i have this [PHONE] phone which broker calls me related to Contoso investor`

The ask included a phone only. The stored question has `[PHONE]`. The file has no raw email, no raw `+380`, and no 10-digit ІПН. The answer and the `remember` result (`saved focus_property=Contoso investor`) have no PII and no mask token.

`evals/runs/` was not grepped. `evals/runs/gateway/requests.jsonl` is still on disk and was not grepped in this run.

## Redis

Human check of local Redis `127.0.0.1:6379`: no `+380`, no ІПН, and no `[EMAIL]`, `[PHONE]`, or `[IPN]`.

One `resp:` cache value still holds a raw email that starts `ir@c`. That is corpus text in the response cache, not this trace.

## Not run

- CLI ask
- Eval task
- API ask that includes an ІПН
- Grep of `evals/runs/`
- Grep of `evals/runs/gateway/requests.jsonl`

## Where a question is written, and where the mask is applied

`mask_pii` in `src/agent/core/pii_mask.py` replaces an email with `[EMAIL]`, a phone with `[PHONE]`, and a checksum-valid 10-digit ІПН with `[IPN]`.

- `src/agent/app/http/utils/deps.py` `_guard_question` applies `mask_pii` before the loop; `POST /ask`, session ask, and `job_runner.run_job` pass that string into `arun`.
- `src/agent/adapters/structured_log.py` `_append_jsonl` runs `_mask_tree` (every string through `mask_pii`) and appends the trace to `log_<UTC>.json`; key-budget alerts use the same helper for `alerts.jsonl`.
- `src/agent/app/http/endpoints/ask.py` hashes the guarded question into `resp:{sha256}` and stores `mask_pii(trace.answer)`; the `/ask` semantic-cache value is that same masked answer.
- `src/agent_eval/run.py` `_masked_question` applies `mask_pii` to the question on the trace copy handed to `write`; scoring keeps the original.
- `src/agent/adapters/trace_files.py` `write_trace` runs `_mask_tree` and writes `evals/runs/<tag>/<task>-r<k>.json`; `main.py` `cmd_agent_eval` is the caller.
- `src/agent/app/http/endpoints/sessions.py` inserts the guarded question into SQLite (`SESSION_DB`, default `output/sessions.sqlite`); the stored answer and the session semantic-cache value are `trace.answer` with no further `mask_pii`.
- `src/agent/app/cli.py` `_run_and_print` runs the raw question and prints the answer and tool results with no `mask_pii`.
- `src/agent/app/cli.py` `handle_feedback_command` appends `last_trace.question` and the answer to `evals/feedback_cases.jsonl`; `append_feedback_case` does not call `mask_pii`.
- `src/agent/app/http/endpoints/jobs.py` stores `body.questions` on Redis `job:{id}` with no `mask_pii`; `run_job` masks only the copy passed to `arun`, and a confirm checkpoint keeps that guarded question while result answers stay raw.
- `src/agent/app/api_bench.py` writes each bench question into `rows.json` and the `REPORT.md` table with no `mask_pii`.
