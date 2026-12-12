# ADR 0001: Async HTTP boundary

## Status

Accepted

## Context

The CLI and `agent-eval` call sync `run`. An HTTP request cannot block the worker on `chat` or `call`.

## Decision

The HTTP path uses the second protocols `achat`, `acall`, `arun`, and `aresume`. FastAPI lifespan opens one shared async Redis client and, when `MCP_URL` is set, one streamable-HTTP MCP client via `open_mcp_http`. A request does not spawn stdio.

Findings: [async HTTP surface](../../tasks/hw04/findings/async-surface.md).

## Consequences

Sync `run`, `resume`, `chat`, and `call` stay for the CLI and the eval runner. The eval runner still calls sync `run`.
