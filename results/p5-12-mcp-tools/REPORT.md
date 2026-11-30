# Eval report: p5-12-mcp-tools

## Meta

| field | value |
| --- | --- |
| tag | p5-12-mcp-tools |
| run_dir | evals/runs/p5-12-mcp-tools |
| summary.json | present |
| command | python main.py agent-eval --only docs_only,calc --repeat 1 --tag p5-12-mcp-tools |
| started_utc | 2026-11-30T15:37:46Z |
| finished_utc | 2026-11-30T15:38:03Z |
| trace_count | 6 |

## Task counts

| metric | value |
| --- | --- |
| traces | 6 |
| pass | 5 |
| fail | 1 |
| pass_rate | 5/6 (0.8333) |

## Pass rates by kind

| kind | traces | pass | fail | pass_rate |
| --- | --- | --- | --- | --- |
| calc | 2 | 1 | 1 | 1/2 |
| docs_only | 4 | 4 | 0 | 4/4 |

## Per-task pass/fail

| task_id | kind | r | stop | pass | tools | seconds |
| --- | --- | --- | --- | --- | --- | --- |
| a01 | docs_only | 1 | answer | True | search_corpus | 3.469000 |
| a02 | docs_only | 1 | answer | True | search_corpus | 2.968000 |
| a03 | docs_only | 1 | answer | True | search_corpus | 2.969000 |
| a04 | docs_only | 1 | answer | True | search_corpus | 2.781000 |
| a05 | calc | 1 | answer | True | search_corpus,calculate | 4.640000 |
| a06 | calc | 1 | answer | False | search_corpus,calculate | 3.485000 |

## Tool names used

| tool | calls |
| --- | --- |
| calculate | 2 |
| search_corpus | 6 |

## Transport counts (all tool calls)

| transport | calls |
| --- | --- |
| mcp | 8 |
| (mcp total) | 8 |
| (non-mcp total) | 0 |

## Pure-tool transports (search_corpus / calculate / property_metrics)

| task_id | r | tool | transport |
| --- | --- | --- | --- |
| a01 | 1 | search_corpus | mcp |
| a02 | 1 | search_corpus | mcp |
| a03 | 1 | search_corpus | mcp |
| a04 | 1 | search_corpus | mcp |
| a05 | 1 | search_corpus | mcp |
| a05 | 1 | calculate | mcp |
| a06 | 1 | search_corpus | mcp |
| a06 | 1 | calculate | mcp |

| transport | pure_tool_calls |
| --- | --- |
| mcp | 8 |

all_pure_tool_calls_transport_mcp: True

## First / last task seconds

| which | task_id | r | seconds |
| --- | --- | --- | --- |
| first | a01 | 1 | 3.469000 |
| last | a06 | 1 | 3.485000 |
