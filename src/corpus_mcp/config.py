"""Server config. Public API: `Config`. Stdlib only; read once, in `main`."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

_HTTP_ALIASES = frozenset({"http", "streamable-http", "streamable_http"})
# Default allow-list omits `internal` (P6.6). Empty ALLOWED_DOC_TYPES still means every kind.
_DEFAULT_ALLOWED_DOC_TYPES = ("listing", "single_asset_om", "fund_om", "other")
_DEFAULT_INDEX_DIR = Path("index_hw03")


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
        """`CORPUS_INDEX_DIR` defaults to `index_hw03` when unset or empty (poisoned agent index).
        `ALLOWED_DOC_TYPES` defaults to every kind except `internal` when the var is absent;
        an explicit empty value means every kind (including `internal`).
        `CORPUS_MCP_TRANSPORT` is `stdio` (default) or `http` / `streamable-http`.
        `CORPUS_MCP_HOST` / `CORPUS_MCP_PORT` apply when transport is http.
        """
        if "ALLOWED_DOC_TYPES" in env:
            names = tuple(n.strip() for n in env["ALLOWED_DOC_TYPES"].split(",") if n.strip())
            allowed: tuple[str, ...] | None = names or None
        else:
            allowed = _DEFAULT_ALLOWED_DOC_TYPES
        index = (env.get("CORPUS_INDEX_DIR", "") or "").strip()
        raw = (env.get("CORPUS_MCP_TRANSPORT", "") or "").strip().lower()
        if raw in _HTTP_ALIASES:
            transport = "http"
        else:
            transport = "stdio"
        host = (env.get("CORPUS_MCP_HOST", "") or "").strip() or "127.0.0.1"
        port_raw = (env.get("CORPUS_MCP_PORT", "") or "").strip() or "8000"
        return cls(
            backend="index",
            index_dir=Path(index) if index else _DEFAULT_INDEX_DIR,
            allowed_doc_types=allowed,
            transport=transport,
            host=host,
            port=int(port_raw),
        )

    def listen_url(self) -> str:
        """Streamable-HTTP endpoint clients and Cursor should use."""
        return f"http://{self.host}:{self.port}/mcp"
