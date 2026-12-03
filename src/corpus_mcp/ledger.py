"""Server-side JSONL ledger. Public API: `JsonlLedger`.

Path from `CORPUS_LEDGER` (default `evals/runs/mcp-ledger/tickets.jsonl`). Never `output/`.
Implements the `tools_core` `Ledger` Protocol.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

DEFAULT_LEDGER = Path("evals/runs/mcp-ledger/tickets.jsonl")


class JsonlLedger:
    """Append-only JSONL file. `find` returns the first record with that `key`."""

    def __init__(self, path: Path) -> None:
        self.path = path

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "JsonlLedger":
        env = os.environ if environ is None else environ
        raw = (env.get("CORPUS_LEDGER", "") or "").strip()
        return cls(Path(raw) if raw else DEFAULT_LEDGER)

    def append(self, record: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(dict(record), ensure_ascii=False) + "\n"
        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(line)
            handle.flush()

    def find(self, key: str) -> dict[str, Any] | None:
        if not self.path.is_file():
            return None
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            if isinstance(record, dict) and record.get("key") == key:
                return record
        return None
