# Report index

Many files are named `REPORT.md`. This page is the map. Open the three sources of truth first. The later sections say what the other files are, so they do not look like competing current reports.

## Open these three

1. [REPORT.md](REPORT.md) — the course write-up. Four chapters in one file: extraction at the top, then `# RAG`, then the HW03 agent write-up (`# HW03`, then `# Agent system`), then `# Production` (the gateway bench). `## Production choice` near the top is the extraction model decision. `# Production` at the bottom is the HW04 bench.
2. [RAG_REPORT.md](RAG_REPORT.md) — the RAG number tables. The `# RAG` chapter points here.
3. [results/final/REPORT.md](results/final/REPORT.md) — the HW03 agent snapshot the README links (pass@1 0.5263). This is not the latest full run.

## Frozen runs

One experiment each.

### Agent eval

Written by `python main.py agent-report`. No TTFT column. Wall time is task seconds.

- [results/final/REPORT.md](results/final/REPORT.md) — the linked snapshot
- [results/20261208T1444Z/REPORT.md](results/20261208T1444Z/REPORT.md) — later full run, pass 0.6364. Not what the README links.
- [results/p5-12-mcp-tools/REPORT.md](results/p5-12-mcp-tools/REPORT.md) — 2026-11-30 docs_only + calc smoke
- [results/p5-22-mcp-writes/REPORT.md](results/p5-22-mcp-writes/REPORT.md) — 2026-12-01 side-effect subset
- [results/p6b-smoke/REPORT.md](results/p6b-smoke/REPORT.md) — 2/2 smoke, no summary.json

### api-bench

Written by `python main.py api-bench`. JSON `/ask`, so TTFT is None or n/a.

- [results/hw04-cache/REPORT.md](results/hw04-cache/REPORT.md) — the bench copied into root `# Production` (before 1567.8 ms, after 17.2 ms). TTFT n/a because this bench does not stream.
- [results/api-bench-20261210T164107Z/REPORT.md](results/api-bench-20261210T164107Z/REPORT.md) — earlier bench, not the root section
- [results/api-bench-20261207T185953Z/REPORT.md](results/api-bench-20261207T185953Z/REPORT.md) — earlier bench, not the root section

### Live stream measurement

New, uncommitted command: `python main.py stream-ttft --sample tests/agent/stream_ttft_sample.json`.

- [results/hw04-stream-ttft-live/REPORT.md](results/hw04-stream-ttft-live/REPORT.md) — the live TTFT report. Median first draft_delta 5015 ms, first tool_start 1352 ms, model first chunk 842 ms. Cache hit excluded. This does not fill older blank TTFT cells.
- [results/hw04-stream-ttft/REPORT.md](results/hw04-stream-ttft/REPORT.md) — an earlier bad client timing. This is not the live measurement.

### Extraction runs

Written by `python main.py eval`. Lowercase `report.md`. Latency is p50/p95, not TTFT. The root AUTO table links them. Directory pattern: `results/<run-id>/report.md`. Latest only: [results/20261026-121226_local_t0_text_v4/report.md](results/20261026-121226_local_t0_text_v4/report.md).

## Copies and raw inputs

Do not treat these as the current report.

- `evals/runs/<tag>/REPORT.md` is a gitignored twin of the same agent report. Same bytes as `results/<tag>/REPORT.md` for final, 20261208T1444Z, p5-12-mcp-tools, p5-22-mcp-writes, and p6b-smoke.
- `evals/runs/p5-mcp-timing/REPORT.md` is gitignored and has no results twin. Hand-written 2026-11-30 timing note.
- `evals/runs/hw04-after-cache` has summary.json only. Root `# Production` cites pass 0.6136. There is no REPORT.md for that tag.
- `output/report-v*.md` is a raw RAG run, gitignored. `python main.py aggregate-reports` folds them into RAG_REPORT.md. RAG_REPORT.md stops at v5 2026-12-10 21:31. A newer raw file `output/report-v5-20261211T151830Z.md` is not in RAG_REPORT.md yet.
- `results/hw04-audit/*.md` are audit notes, not reports. Root `## Pitfalls` links several of them.

## Traps

- A fresh `python main.py api-bench` replaces root REPORT.md from `# Production` down, including the hand-written `## Eval after cache` and `## Pitfalls` sections.
- `agent-report` does not edit root REPORT.md. It writes `results/<tag>/REPORT.md` and a gitignored copy under `evals/runs/<tag>/`.
- Do not rename these to REPORT_RAG.md or REPORT_AGENT.md. The commands write these paths.
