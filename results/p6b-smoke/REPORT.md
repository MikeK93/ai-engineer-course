# Eval report: p6b-smoke

## Meta

| field | value |
| --- | --- |
| tag | p6b-smoke |
| run_dir | evals/runs/p6b-smoke |
| summary.json | absent |
| first_trace_mtime_utc | 2026-12-01T20:58:18Z |
| last_trace_mtime_utc | 2026-12-01T20:58:20Z |

## Task counts

| metric | value |
| --- | --- |
| traces | 2 |
| pass | 2 |
| fail | 0 |
| pass_rate | 2/2 (1.0000) |

## Pass rates by kind

| kind | traces | pass | fail | pass_rate |
| --- | --- | --- | --- | --- |
| docs_only | 1 | 1 | 0 | 1/1 |
| no_tool | 1 | 1 | 0 | 1/1 |

## Per-task pass/fail

| task_id | kind | r | stop | pass | tools | seconds |
| --- | --- | --- | --- | --- | --- | --- |
| a01 | docs_only | 1 | answer | True | search_corpus | 4.891000 |
| a09 | no_tool | 1 | answer | True | - | 1.937000 |

## Tool names used

| tool | calls |
| --- | --- |
| search_corpus | 1 |

## Transport counts (all tool calls)

| transport | calls |
| --- | --- |
| mcp | 1 |
| (mcp total) | 1 |
| (non-mcp total) | 0 |

## Pure-tool transports (search_corpus / calculate / property_metrics)

| task_id | r | tool | transport |
| --- | --- | --- | --- |
| a01 | 1 | search_corpus | mcp |

| transport | pure_tool_calls |
| --- | --- |
| mcp | 1 |

all_pure_tool_calls_transport_mcp: True

## First / last task seconds

| which | task_id | r | seconds |
| --- | --- | --- | --- |
| first | a01 | 1 | 4.891000 |
| last | a09 | 1 | 1.937000 |
