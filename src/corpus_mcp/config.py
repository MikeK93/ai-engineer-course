"""Server config. Public API: `Config`. Stdlib only; read once, in `main`."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Config:
    """`backend` is a label for the startup log: `index` in production, `fake` in the test entry."""

    backend: str
    index_dir: Path | None
    allowed_doc_types: tuple[str, ...] | None

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "Config":
        """`CORPUS_INDEX_DIR` is the directory of the HW02 index; the default index when unset or empty.
        `ALLOWED_DOC_TYPES=a,b` is a comma list; empty or unset means every kind.
        """
        names = tuple(n.strip() for n in env.get("ALLOWED_DOC_TYPES", "").split(",") if n.strip())
        index = env.get("CORPUS_INDEX_DIR", "")
        return cls(backend="index", index_dir=Path(index) if index else None, allowed_doc_types=names or None)
