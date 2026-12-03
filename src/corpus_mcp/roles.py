"""Role labels for the MCP server. Public API: `Role`, `role_from_env`."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

Role = Literal["reader", "writer"]


def role_from_env(environ: Mapping[str, str] | None = None) -> Role:
    """`ROLE` from env (`reader` / `writer`). Unset or unknown -> `reader` (no write tools listed)."""
    import os

    env = os.environ if environ is None else environ
    raw = (env.get("ROLE", "") or "").strip().lower()
    if raw == "writer":
        return "writer"
    if raw == "reader":
        return "reader"
    # Safe default when unset: reader cannot write.
    return "reader"
