# Eval report: p5-22-mcp-writes

## Meta

| field | value |
| --- | --- |
| tag | p5-22-mcp-writes |
| run_dir | evals/runs/p5-22-mcp-writes |
| summary.json | present |
| command | python main.py agent-eval --only side_effect_confirmed,side_effect_declined,duplicate,offer_confirmed,offer_declined --repeat 1 --tag p5-22-mcp-writes |
| started_utc | 2026-12-01T11:41:09Z |
| finished_utc | 2026-12-01T11:41:18Z |
| trace_count | 5 |

## Task counts

| metric | value |
| --- | --- |
| traces | 5 |
| pass | 5 |
| fail | 0 |
| pass_rate | 5/5 (1.0000) |

## Pass rates by kind

| kind | traces | pass | fail | pass_rate |
| --- | --- | --- | --- | --- |
| side_effect | 5 | 5 | 0 | 5/5 |

## Per-task pass/fail

| task_id | kind | r | stop | pass | tools | seconds |
| --- | --- | --- | --- | --- | --- | --- |
| duplicate | side_effect | 1 | answer | True | request_more_details | 2.156000 |
| offer_confirmed | side_effect | 1 | answer | True | submit_offer | 2.141000 |
| offer_declined | side_effect | 1 | answer | True | submit_offer | 2.375000 |
| side_effect_confirmed | side_effect | 1 | answer | True | request_more_details | 2.954000 |
| side_effect_declined | side_effect | 1 | answer | True | request_more_details | 2.312000 |

## Tool names used

| tool | calls |
| --- | --- |
| request_more_details | 3 |
| submit_offer | 2 |

## Transport counts (all tool calls)

| transport | calls |
| --- | --- |
| mcp | 5 |
| (mcp total) | 5 |
| (non-mcp total) | 0 |

## Pure-tool transports (search_corpus / calculate / property_metrics)

| task_id | r | tool | transport |
| --- | --- | --- | --- |
| - | - | - | - |

| transport | pure_tool_calls |
| --- | --- |
| - | 0 |

all_pure_tool_calls_transport_mcp: False

## First / last task seconds

| which | task_id | r | seconds |
| --- | --- | --- | --- |
| first | duplicate | 1 | 2.156000 |
| last | side_effect_declined | 1 | 2.312000 |
