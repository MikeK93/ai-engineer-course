"""Exact response cache. Public API: `normalize_question`, `cache_key`, `fetch`, `store`, `index_version`, `fetch_stream`, `store_stream`.

Errors are not written. The key changes when the prompt version or the index version changes.
JSON reads `resp:`. Live SSE reads `sresp:v1:` and ignores a legacy string.
"""

import hashlib
import json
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


def _stream_record(raw: str) -> str | None:
    """A versioned verified answer, or None for legacy text and flagged rows."""
    try:
        row = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(row, dict) or row.get("v") != 1 or row.get("unverified") is not False:
        return None
    answer = row.get("answer")
    if not isinstance(answer, str) or not answer:
        return None
    return answer


async def fetch_stream(client, key: str) -> str | None:
    """Verified SSE answer, or None. A legacy string is not treated as verified."""
    raw = await client.get(f"sresp:v1:{key}")
    if raw is None:
        return None
    if not isinstance(raw, str):
        raw = raw.decode()
    return _stream_record(raw)


async def store_stream(
    client, key: str, answer: str, *, ttl: int, error: bool, unverified: bool
) -> None:
    """Store one completed unflagged SSE answer. Errors and flagged answers are skipped."""
    if error or unverified or not answer:
        return
    payload = json.dumps({"v": 1, "answer": answer, "unverified": False})
    await client.set(f"sresp:v1:{key}", payload, ex=ttl)
