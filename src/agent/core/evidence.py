"""Build Evidence from a tool result model. Public API: `extract_evidence`."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ValidationError

from src.agent.domain.evidence import Evidence


def extract_evidence(text: str, model: type[BaseModel]) -> Evidence | None:
    """Validate `text` with `model` and collect `chunk_id` values in appearance order.

    Returns None when the text is not valid for the model or yields no chunk ids.
    """
    try:
        parsed = model.model_validate_json(text)
    except (ValidationError, ValueError):
        return None
    ids = _chunk_ids(parsed.model_dump())
    if not ids:
        return None
    return Evidence(chunk_ids=frozenset(ids), order=tuple(ids))


def _chunk_ids(payload: Any) -> list[str]:
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        items = [payload]
    else:
        return []
    ids: list[str] = []
    for item in items:
        if isinstance(item, dict) and item.get("chunk_id"):
            ids.append(str(item["chunk_id"]))
    return ids
