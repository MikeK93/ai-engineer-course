"""Server config. Public API: `Config`. Stdlib only; read once, in `main`."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

_HTTP_ALIASES = frozenset({"http", "streamable-http", "streamable_http"})


@dataclass(frozen=True)
class Config:
    """`backend` is a label for the startup log: `index` in production, `fake` in the test entry.

    `transport` is `stdio` (default) or `http` (streamable-HTTP via mcp 2.3).
    """

    backend: str
    index_dir: Path | None
    allowed_doc_types: tuple[str, ...] | None
    transport: str = "stdio"
    host: str = "127.0.0.1"
    port: int = 8000

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "Config":
        """`CORPUS_INDEX_DIR` is the directory of the HW02 index; the default index when unset or empty.
        `ALLOWED_DOC_TYPES=a,b` is a comma list; empty or unset means every kind.
        `CORPUS_MCP_TRANSPORT` is `stdio` (default) or `http` / `streamable-http`.
        `CORPUS_MCP_HOST` / `CORPUS_MCP_PORT` apply when transport is http.
        """
        names = tuple(n.strip() for n in env.get("ALLOWED_DOC_TYPES", "").split(",") if n.strip())
        index = env.get("CORPUS_INDEX_DIR", "")
        raw = (env.get("CORPUS_MCP_TRANSPORT", "") or "").strip().lower()
        if raw in _HTTP_ALIASES:
            transport = "http"
        else:
            transport = "stdio"
        host = (env.get("CORPUS_MCP_HOST", "") or "").strip() or "127.0.0.1"
        port_raw = (env.get("CORPUS_MCP_PORT", "") or "").strip() or "8000"
        return cls(
            backend="index",
            index_dir=Path(index) if index else None,
            allowed_doc_types=names or None,
            transport=transport,
            host=host,
            port=int(port_raw),
        )

    def listen_url(self) -> str:
        """Streamable-HTTP endpoint clients and Cursor should use."""
        return f"http://{self.host}:{self.port}/mcp"
