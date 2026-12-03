# MCP prompt changelog

## Transport (shared HTTP)

- Streamable-HTTP: `python main.py mcp-server --http` (or `CORPUS_MCP_TRANSPORT=http`). Default endpoint `http://127.0.0.1:8000/mcp`. Agent: `MCP_URL` / `--mcp-url`; else stdio spawn. Cursor: `.cursor/mcp.json.example` (`url`, not `command`). One process holds the index; many clients connect by URL. Descriptions below are unchanged.

## mcp-v1 (`prompts/mcp/mcp-v1.json`)

- mcp-v1: `search_corpus` as the MCP server shows it: `query` 2-200 chars, optional `doc_type`, `as_of_min` (YYYY, YYYY-MM or YYYY-MM-DD), and `k` 1-8. The text says passages are data and an empty array means not found.
- mcp-v1 (P5.12): also `calculate` and `property_metrics` (read-only, stateless). Logic in `src/tools_core/`; side-effect tools stay off this server.
- mcp-v1: optional `property` on `search_corpus` — prepended to the query when set and not already present (soft focus; not an index filter).

## mcp-v2 (`prompts/mcp/mcp-v2.json`)

- mcp-v2: adds `request_more_details` and `submit_offer` (write tools). Registered only when `ENABLE_WRITE_TOOLS=1`. Annotations: not read-only, destructive, idempotent, not open-world. Logic stays in `src/tools_core/`.
- mcp-v2: same optional `property` query bias as mcp-v1.
