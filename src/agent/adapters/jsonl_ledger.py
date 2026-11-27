"""JSONL ledger. Public API: `ListingsRequestJsonStore`.

`TICKETS_PATH` selects the file. When it is absent the file is `output/tickets.jsonl`.
Each record is one appended line, then flushed. The file is not replaced as a whole.
"""

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any


class ListingsRequestJsonStore:
    """Append-only ticket file. `find` returns the first record with that `key`."""

    def __init__(self, path: Path) -> None:
        self.path = path

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "ListingsRequestJsonStore":
        """Open the ledger named by `TICKETS_PATH`, or `output/tickets.jsonl`."""
        env = os.environ if environ is None else environ
        return cls(Path(env.get("TICKETS_PATH", "output/tickets.jsonl")))

    def append(self, record: Mapping[str, Any]) -> None:
        """Add one JSON line. The parent directory is created when it is missing."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(dict(record), ensure_ascii=False) + "\n"
        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(line)
            handle.flush()

    def find(self, key: str) -> dict[str, Any] | None:
        """The first stored record whose `key` matches, or None."""
        if not self.path.is_file():
            return None
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            if isinstance(record, dict) and record.get("key") == key:
                return record
        return None
