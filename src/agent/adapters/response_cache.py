"""Exact response cache. Public API: `normalize_question`, `cache_key`, `fetch`, `store`, `index_version`.

Errors are not written. The key changes when the prompt version or the index version changes.
"""

import hashlib
import logging
from pathlib import Path

_log = logging.getLogger(__name__)


def normalize_question(question: str) -> str:
    """Lowercase and collapse whitespace so equal questions share a key."""
    return " ".join(question.lower().split())


def index_version(env) -> str:
    """Corpus index stamp. Call once at startup and pass the string into `cache_key`.

    `CORPUS_INDEX_VERSION` wins when set. Otherwise the newest file mtime in
    `CORPUS_INDEX_DIR` (default `index_hw03`). A rebuild changes that mtime.
    """
    pinned = str(env.get("CORPUS_INDEX_VERSION", "")).strip()
    if pinned:
        return pinned
    root = Path(str(env.get("CORPUS_INDEX_DIR", "")).strip() or "index_hw03")
    newest = max((path.stat().st_mtime_ns for path in root.rglob("*") if path.is_file()), default=0)
    if newest == 0:
        _log.warning(
            "cache index_version is 0; %s has no index files. Mount the index or set CORPUS_INDEX_VERSION",
            root,
        )
    return str(newest)


def cache_key(
    *,
    question: str,
    model: str,
    prompt_version: str,
    autonomy: str,
    tool_fingerprint: str,
    index_version: str,
) -> str:
    """sha256 of every input that changes the answer."""
    material = "\n".join(
        (
            normalize_question(question),
            model,
            prompt_version,
            autonomy,
            tool_fingerprint,
            index_version,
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
