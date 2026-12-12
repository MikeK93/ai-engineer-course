"""Semantic cache on the gateway Redis client. Public API: `scope_key`, `lookup`, `remember`.

shortcut: linear scan of one Redis list per scope, upgrade when a scope outgrows a demo.
Unset `min_cosine` makes `lookup` return None. The scope excludes the question text.
"""

import hashlib
import json
import math


def scope_key(
    *,
    model: str,
    prompt_version: str,
    autonomy: str,
    tool_fingerprint: str,
    index_version: str,
    session_id: str = "",
    history_fingerprint: str = "",
) -> str:
    """sha256 of every input that changes the answer except the question text.

    `session_id` and `history_fingerprint` keep one conversation from reusing another.
    """
    material = "\n".join(
        (
            model,
            prompt_version,
            autonomy,
            tool_fingerprint,
            index_version,
            session_id,
            history_fingerprint,
        )
    )
    return hashlib.sha256(material.encode()).hexdigest()


def min_cosine(env) -> float | None:
    """Cosine cutoff from `SEMANTIC_CACHE_MIN_COSINE`. Unset means off."""
    raw = str(env.get("SEMANTIC_CACHE_MIN_COSINE", "")).strip()
    if not raw:
        return None
    return float(raw)


def _cosine(left: list[float], right: list[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


async def lookup(client, scope: str, vector: list[float], *, min_cosine: float | None) -> str | None:
    """Nearest stored answer in this scope at or above `min_cosine`, or None."""
    if min_cosine is None:
        return None
    best: tuple[float, str] | None = None
    for raw in await client.lrange(f"sem:{scope}", 0, -1):
        row = json.loads(raw)
        score = _cosine(vector, row["v"])
        if score < min_cosine:
            continue
        if best is None or score > best[0]:
            best = (score, row["a"])
    return best[1] if best else None


async def remember(client, scope: str, vector: list[float], answer: str, *, ttl: int, error: bool) -> None:
    """Store one successful answer. An error or an empty answer is left unwritten."""
    if error or not answer:
        return
    key = f"sem:{scope}"
    await client.rpush(key, json.dumps({"v": vector, "a": answer}))
    await client.expire(key, ttl)
