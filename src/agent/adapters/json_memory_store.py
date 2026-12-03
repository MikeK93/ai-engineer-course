"""JSON file memory store. Public API: `JsonMemoryStore`.

One file holds the whole memory document. A missing or corrupt file loads as `{}`.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any


class JsonMemoryStore:
    """`MemoryStorePort` backed by one UTF-8 JSON file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def load(self) -> dict[str, Any]:
        """Read the file, or `{}` when it is missing or not a JSON object."""
        if not self.path.is_file():
            return {}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return {}
        if not isinstance(payload, dict):
            return {}
        return payload

    def save(self, data: Mapping[str, Any]) -> None:
        """Replace the file with `data`. Creates parent directories when needed."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(dict(data), ensure_ascii=False, indent=1)
        self.path.write_text(text + "\n", encoding="utf-8")
