"""Corpus MCP server. Public API: `build_server`, `SearchBackend`, `DENIED`, `TOOLS`, `WRITE_TOOLS`, `main`.

`build_server` registers tools from the explicit `TOOLS` list. Write tools from
`WRITE_TOOLS` attach only when `enable_write_tools` is true. Each tool module
exposes `register(server, **deps)`. Descriptions load once here and are passed in.
Stdout is the protocol: never `print()` here. Logs go to stderr.
"""

import json
import logging
import os
import sys
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from src.corpus_mcp.config import Config
from src.corpus_mcp.index_backend import IndexBackend, IndexUnavailable
from src.corpus_mcp.audit import AuditLedger
from src.corpus_mcp.ledger import JsonlLedger
from src.corpus_mcp.policy import DENIED
from src.corpus_mcp.roles import Role, role_from_env
from src.corpus_mcp.tools import calculate as calculate_tool
from src.corpus_mcp.tools import property_metrics as property_metrics_tool
from src.corpus_mcp.tools import request_more_details as request_more_details_tool
from src.corpus_mcp.tools import search_corpus as search_corpus_tool
from src.corpus_mcp.tools import submit_offer as submit_offer_tool
from src.corpus_mcp.tools.search_corpus import DocType, SearchBackend

log = logging.getLogger("corpus_mcp")
ROOT = Path(__file__).resolve().parents[2]
DESCRIPTIONS_V1 = ROOT / "prompts" / "mcp" / "mcp-v1.json"
DESCRIPTIONS_V2 = ROOT / "prompts" / "mcp" / "mcp-v2.json"

# Greppable ordered list. Adding a read tool = new module + one line here.
TOOLS = (
    search_corpus_tool.register,
    calculate_tool.register,
    property_metrics_tool.register,
)

# Write tools: registered only when ENABLE_WRITE_TOOLS=1.
WRITE_TOOLS = (
    request_more_details_tool.register,
    submit_offer_tool.register,
)


def build_server(
    backend: SearchBackend,
    allowed_doc_types: tuple[str, ...] | None = None,
    *,
    tools: tuple = TOOLS,
    write_tools: tuple = WRITE_TOOLS,
    enable_write_tools: bool = False,
    ledger: JsonlLedger | None = None,
    audit: AuditLedger | None = None,
    caller: str = "mcp",
    role: Role = "writer",
    descriptions_path: Path | None = None,
) -> MCPServer:
    """One server over `backend`. `allowed_doc_types` None allows every kind.

    `tools` defaults to `TOOLS`. Pass an extended tuple in tests to register a dummy.
    Write tools attach only when `enable_write_tools` and `role` is `writer`.
    """
    if descriptions_path is not None:
        path = descriptions_path
    elif enable_write_tools:
        path = DESCRIPTIONS_V2
    else:
        path = DESCRIPTIONS_V1
    descriptions = json.loads(path.read_text(encoding="utf-8"))
    server = MCPServer("hw03-corpus")
    deps: dict = {
        "descriptions": descriptions,
        "backend": backend,
        "allowed_doc_types": allowed_doc_types,
        "role": role,
    }
    for register in tools:
        register(server, **deps)
    if enable_write_tools and role == "writer":
        store = ledger or JsonlLedger.from_env()
        audit_store = audit or AuditLedger.from_env()
        write_deps = {
            **deps,
            "ledger": store,
            "caller": caller,
            "audit": audit_store,
        }
        for register in write_tools:
            register(server, **write_deps)
    return server


def serve(
    config: Config,
    backend: SearchBackend,
    *,
    enable_write_tools: bool = False,
    role: Role | None = None,
) -> None:
    """Log, build and run the server on `backend`. Shared by `main` and the test entry.

    Stdio is the default. `transport=http` runs streamable-HTTP (one process, index once).
    Stdout stays clean: never `print()`; logs go to stderr.
    """
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    allowed = config.allowed_doc_types
    resolved = role if role is not None else role_from_env()
    log.info(
        "corpus-mcp: starting, backend=%s, index=%s, transport=%s, allowed_doc_types=%s, write_tools=%s, role=%s",
        config.backend,
        config.index_dir or "default",
        config.transport,
        ",".join(allowed) if allowed else "all",
        enable_write_tools,
        resolved,
    )
    if enable_write_tools and resolved != "writer":
        log.warning(
            "corpus-mcp: ENABLE_WRITE_TOOLS=1 but ROLE=%s — write tools not listed; set ROLE=writer",
            resolved,
        )
    server = build_server(
        backend, allowed, enable_write_tools=enable_write_tools, role=resolved
    )
    url = config.listen_url()
    if config.transport == "http":
        log.info("corpus-mcp: ready, streamable-http at %s (Ctrl+C to stop)", url)
        server.run(transport="streamable-http", host=config.host, port=config.port)
        return
    log.info(
        "corpus-mcp: ready, waiting for JSON-RPC on stdin (Ctrl+C to stop); "
        "no HTTP URL in stdio mode — for Cursor/shared clients use --http → %s",
        url,
    )
    server.run()


def main() -> None:
    """Run the server with the index, transport, and allow-list from env, read once."""
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    config = Config.from_env(os.environ)
    enable_write = (os.environ.get("ENABLE_WRITE_TOOLS", "") or "").strip() == "1"
    try:
        backend = IndexBackend(config.index_dir)
    except IndexUnavailable as exc:
        log.error("corpus-mcp: %s", exc)
        raise SystemExit(1) from None
    serve(config, backend, enable_write_tools=enable_write, role=role_from_env())


if __name__ == "__main__":
    main()
