"""Append-only audit ledger. Public API: `AuditLedger`.

Path from `CORPUS_AUDIT` (default `evals/runs/mcp-audit/audit.jsonl`). Never `output/`.
Raw args are not stored — only `args_sha256`.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

log = logging.getLogger("corpus_mcp.audit")

DEFAULT_AUDIT = Path("evals/runs/mcp-audit/audit.jsonl")
Decision = Literal[
    "proposed",
    "confirmed",
    "declined",
    "cancelled",
    "unsupported",
    "denied",
    "duplicate",
]


class AuditLedger:
    def __init__(self, path: Path) -> None:
        self.path = path

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "AuditLedger":
        env = os.environ if environ is None else environ
        raw = (env.get("CORPUS_AUDIT", "") or "").strip()
        return cls(Path(raw) if raw else DEFAULT_AUDIT)

    def record(
        self,
        *,
        role: str,
        tool: str,
        args: Mapping[str, Any],
        decision: Decision,
        key: str | None = None,
    ) -> None:
        line = {
            "ts": time.time(),
            "role": role,
            "tool": tool,
            "args_sha256": _args_sha(args),
            "decision": decision,
            "key": key,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(line, ensure_ascii=False) + "\n"
        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
        log.info("audit decision=%s tool=%s role=%s", decision, tool, role)


def _args_sha(args: Mapping[str, Any]) -> str:
    material = json.dumps(dict(args), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()
