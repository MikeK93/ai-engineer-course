"""JSON file memory store. Public API: `JsonMemoryStore`.

One file holds the whole memory document. A missing or corrupt file loads as `{}`.
`aload` / `asave` run the file work on a thread. One lock covers every update.
"""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Mapping
from pathlib import Path
from typing import Any


class JsonMemoryStore:
    """`MemoryStorePort` backed by one UTF-8 JSON file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def load(self) -> dict[str, Any]:
        """Read the file, or `{}` when it is missing or not a JSON object."""
        with self._lock:
            return self._read()

    def save(self, data: Mapping[str, Any]) -> None:
        """Replace the file with `data`. Creates parent directories when needed."""
        with self._lock:
            self._write(data)

    async def aload(self) -> dict[str, Any]:
        """`load` on a worker thread."""
        return await asyncio.to_thread(self.load)

    async def asave(self, data: Mapping[str, Any]) -> None:
        """`save` on a worker thread."""
        await asyncio.to_thread(self.save, data)

    def _read(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return {}
        if not isinstance(payload, dict):
            return {}
        return payload

    def _write(self, data: Mapping[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(dict(data), ensure_ascii=False, indent=1)
        self.path.write_text(text + "\n", encoding="utf-8")
