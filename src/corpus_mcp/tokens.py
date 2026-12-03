"""Propose/commit token fallback when elicitation is unavailable. Public API: `TokenStore`.

Enabled only when CONFIRM_MODE=token. The human retypes the token out of band;
the model must not be able to invent a valid unused token without seeing it.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass
class _Pending:
    token: str
    tool: str
    args_hash: str
    expires_at: float


class TokenStore:
    """One-time tokens bound to tool + args hash. Default TTL 120 s."""

    def __init__(
        self,
        *,
        ttl_seconds: float = 120.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._ttl = ttl_seconds
        self._clock = clock or time.monotonic
        self._pending: dict[str, _Pending] = {}

    def propose(self, tool: str, args: dict[str, Any]) -> str:
        """Return a fresh token for these exact args. Older tokens for the same hash stay until used/expired."""
        args_hash = args_digest(args)
        token = secrets.token_urlsafe(16)
        self._pending[token] = _Pending(
            token=token,
            tool=tool,
            args_hash=args_hash,
            expires_at=self._clock() + self._ttl,
        )
        return token

    def commit(self, token: str, tool: str, args: dict[str, Any]) -> str | None:
        """Validate once. Return None when ok, else an ERROR: reason. Consumes the token."""
        item = self._pending.pop(token, None)
        if item is None:
            return "ERROR: unknown or reused confirmation token"
        if self._clock() > item.expires_at:
            return "ERROR: confirmation token expired"
        if item.tool != tool or item.args_hash != args_digest(args):
            return "ERROR: confirmation token does not match args"
        return None


def args_digest(args: dict[str, Any]) -> str:
    material = json.dumps(args, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()
