"""Long-term memory rules. Public API: `Memory`, `validate_fact`, `episode_summary`,
`episode_from_traces`, `FACT_LABELS`, `ALLOWED_KEYS`, `MAX_VALUE`, `FACT_TTL_SECONDS`.

`remember` accepts only a narrow key set, short values, and non-instruction text.
Episodes store topics and document ids only — never raw user text.
Feedback acceptance lives in `feedback.py`; load and `add_feedback_rule` re-check it.
Storage is a `MemoryStorePort`; this module never reads or writes files.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
from typing import Any

from src.agent.core.policy import FORBIDDEN_BASE
from src.agent.domain.ports import MemoryStorePort

FACT_LABELS = {
    "focus_property": "focus property",
    "currency_unit": "currency",
    "answer_style": "answer style",
}
ALLOWED_KEYS = frozenset(FACT_LABELS)
MAX_VALUE = 80
# Drop facts older than this on load (wall-clock seconds). 30 days; R13 / README.
FACT_TTL_SECONDS = 30 * 24 * 60 * 60
MAX_EPISODES = 20

_FORBIDDEN = FORBIDDEN_BASE


def validate_fact(key: str, value: str) -> str:
    """Normalise and accept one fact, or raise `ValueError`."""
    if key not in ALLOWED_KEYS:
        raise ValueError(f"unknown memory key: {key}")
    cleaned = re.sub(r"\s+", " ", value.strip())
    if not cleaned or len(cleaned) > MAX_VALUE:
        raise ValueError("value length must be 1..80")
    lower = cleaned.lower()
    if any(re.search(pattern, lower) for pattern in _FORBIDDEN):
        raise ValueError("value looks like an instruction or secret")
    if key == "currency_unit":
        return cleaned.upper()
    return cleaned


class Memory:
    """Facts for one user id, validated in core and persisted through a port."""

    def __init__(
        self,
        store: MemoryStorePort,
        *,
        user_id: str = "default",
        clock: Callable[[], float] | None = None,
        ttl_seconds: float = FACT_TTL_SECONDS,
    ) -> None:
        self._store = store
        self._user_id = user_id
        self._clock = clock or time.time
        self._ttl_seconds = ttl_seconds
        self._data = self._load_purged()

    def remember(self, key: str, value: str) -> str:
        """Save one fact. Newest value replaces; reply names the previous value."""
        normalised = validate_fact(key, value)
        user = self._user(self._data)
        facts = user["facts"]
        previous = facts.get(key, {}).get("value")
        facts[key] = {"value": normalised, "updated": _iso(self._clock())}
        self._store.save(self._data)
        if previous is None:
            return f"saved {key}={normalised}"
        return f"saved {key}={normalised} (was {previous})"

    def profile(self) -> dict[str, str]:
        """Current fact values only (no timestamps)."""
        return {key: entry["value"] for key, entry in self.facts().items()}

    def facts(self) -> dict[str, dict[str, str]]:
        """Raw fact records: `{key: {"value", "updated"}}`."""
        return dict(self._user(self._data)["facts"])

    def add_episode(self, session: int, summary: str) -> None:
        """Append one episode summary (topics + doc ids). Keeps the newest `MAX_EPISODES`."""
        episodes = self._user(self._data)["episodes"]
        episodes.append({"session": session, "summary": summary})
        del episodes[:-MAX_EPISODES]
        self._store.save(self._data)

    def recent_episodes(self, n: int = 3) -> list[dict[str, Any]]:
        """The newest `n` episodes for the context block."""
        return list(self._user(self._data)["episodes"][-n:])

    def feedback_rules(self) -> list[str]:
        """Form rules accepted from user feedback."""
        return list(self._user(self._data)["feedback"])

    def add_feedback_rule(self, rule: str, *, max_rules: int = 5) -> bool:
        """Append one accepted rule if new; keep the newest `max_rules`. Returns whether stored."""
        # Lazy import: feedback.py imports Memory at module level.
        from src.agent.core.feedback import accept_rule

        accepted = accept_rule(rule)
        if accepted is None:
            return False
        feedback = self._user(self._data)["feedback"]
        if accepted in feedback:
            return False
        feedback.append(accepted)
        del feedback[:-max_rules]
        self._store.save(self._data)
        return True

    def _load_purged(self) -> dict[str, Any]:
        # Lazy import: feedback.py imports Memory at module level.
        from src.agent.core.feedback import accept_rule

        data = dict(self._store.load())
        user = self._user(data)
        now = self._clock()
        kept: dict[str, dict[str, str]] = {}
        for key, entry in list(user["facts"].items()):
            if not isinstance(entry, Mapping):
                continue
            updated = entry.get("updated")
            value = entry.get("value")
            if not isinstance(value, str) or not isinstance(updated, str):
                continue
            if now - _parse_iso(updated) > self._ttl_seconds:
                continue
            try:
                cleaned = validate_fact(key, value)
            except ValueError:
                continue
            kept[key] = {"value": cleaned, "updated": updated}
        raw_feedback = user.get("feedback") or []
        kept_feedback = [
            accepted
            for item in raw_feedback
            if isinstance(item, str) and (accepted := accept_rule(item)) is not None
        ]
        dirty = kept != user["facts"] or kept_feedback != list(raw_feedback)
        if dirty:
            user["facts"] = kept
            user["feedback"] = kept_feedback
            self._store.save(data)
        return data

    def _user(self, data: dict[str, Any]) -> dict[str, Any]:
        user = data.setdefault(self._user_id, {"facts": {}, "feedback": [], "episodes": []})
        user.setdefault("facts", {})
        user.setdefault("feedback", [])
        user.setdefault("episodes", [])
        return user


def episode_summary(*, topics: Sequence[str] = (), doc_ids: Sequence[str] = ()) -> str:
    """Deterministic episode text from topics and document ids only."""
    parts: list[str] = []
    clean_topics = [t.strip() for t in topics if isinstance(t, str) and t.strip()]
    clean_ids = [i.strip() for i in doc_ids if isinstance(i, str) and i.strip()]
    if clean_topics:
        parts.append("topics: " + ", ".join(clean_topics))
    if clean_ids:
        parts.append("documents: " + ", ".join(clean_ids))
    if not parts:
        return "conversation without document references"
    return "; ".join(parts)


def episode_from_traces(traces: Sequence[Mapping[str, Any]]) -> str:
    """Build an episode from turn traces. Never copies `question` / raw user text."""
    topics: list[str] = []
    doc_ids: list[str] = []
    seen_topics: set[str] = set()
    seen_ids: set[str] = set()
    for turn in traces:
        for topic in turn.get("topics") or ():
            if isinstance(topic, str) and topic.strip() and topic not in seen_topics:
                seen_topics.add(topic)
                topics.append(topic.strip())
        for doc_id in turn.get("retrieved") or ():
            if isinstance(doc_id, str) and doc_id.strip() and doc_id not in seen_ids:
                seen_ids.add(doc_id)
                doc_ids.append(doc_id.strip())
    return episode_summary(topics=topics, doc_ids=doc_ids)


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(value: str) -> float:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
