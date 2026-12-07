"""Exact response cache. Public API: `normalize_question`, `cache_key`, `fetch`, `store`.

Errors are not written. The key changes when the prompt version changes.
"""

import hashlib


def normalize_question(question: str) -> str:
    """Lowercase and collapse whitespace so equal questions share a key."""
    return " ".join(question.lower().split())


def cache_key(
    *,
    question: str,
    model: str,
    prompt_version: str,
    autonomy: str,
    tool_fingerprint: str,
) -> str:
    """sha256 of every input that changes the answer."""
    material = "\n".join(
        (
            normalize_question(question),
            model,
            prompt_version,
            autonomy,
            tool_fingerprint,
        )
    )
    return hashlib.sha256(material.encode()).hexdigest()


async def fetch(client, key: str) -> str | None:
    """Return the stored answer, or None on a miss."""
    return await client.get(f"resp:{key}")


async def store(client, key: str, answer: str, *, ttl: int, error: bool) -> None:
    """Store a successful answer with a TTL. An error is left unwritten."""
    if error:
        return
    await client.set(f"resp:{key}", answer, ex=ttl)
