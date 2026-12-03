"""Semantic reuse of RAG completions. Public API: `AnswerCache`, `open_answer_cache`.

A hit needs the same model, system prompt, and packed sources (scope), a question vector within
`ANSWER_CACHE_MIN_COSINE` of a stored one, and a row younger than the TTL. Retrieval still runs;
this module only decides whether to skip the model call.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from .config import ANSWER_CACHE, ANSWER_CACHE_MIN_COSINE, ANSWER_CACHE_TTL_MINUTES
from .llm_rag import SYSTEM_PROMPT, Completion

Vector = list[float]
EmbedQuery = Callable[[str], Vector]


class AnswerCache:
    def __init__(
        self,
        path: Path,
        embed: EmbedQuery,
        *,
        system_path: Path = SYSTEM_PROMPT,
        min_cosine: float = ANSWER_CACHE_MIN_COSINE,
        ttl_minutes: int = ANSWER_CACHE_TTL_MINUTES,
    ):
        self._embed = embed
        self._system_path = system_path
        self._min_cosine = min_cosine
        self._ttl_s = max(0, ttl_minutes) * 60
        self._db = self._open(path)

    def get(self, question: str, *, model: str, sources: str) -> Completion | None:
        """Nearest fresh row in this scope whose cosine clears the threshold, or None."""
        started = time.perf_counter()
        scope = self._scope(model, sources)
        query = np.asarray(self._embed(question.strip()), dtype=np.float32)
        best: tuple[float, Completion] | None = None
        now = time.time()
        stale: list[int] = []
        for row_id, vec, payload, created_at in self._rows(scope):
            if now - created_at >= self._ttl_s:
                stale.append(row_id)
                continue
            score = float(np.dot(query, np.frombuffer(vec, dtype=np.float32)))
            if score < self._min_cosine:
                continue
            if best is None or score > best[0]:
                best = (score, self._completion(payload, time.perf_counter() - started))
        self._drop(stale)
        return best[1] if best else None

    def put(self, question: str, completion: Completion, *, model: str, sources: str) -> None:
        """Store a successful completion with the question vector for this scope."""
        scope = self._scope(model, sources)
        vec = np.asarray(self._embed(question.strip()), dtype=np.float32)
        body = {
            "found": completion.found,
            "answer": completion.answer,
            "citations": list(completion.citations),
            "prompt_tokens": completion.prompt_tokens,
            "completion_tokens": completion.completion_tokens,
        }
        created = datetime.now(timezone.utc).timestamp()
        self._db.execute(
            "INSERT INTO answers (scope, vec, completion, created_at) VALUES (?, ?, ?, ?)",
            (scope, vec.tobytes(), json.dumps(body), created),
        )
        self._db.commit()

    def _scope(self, model: str, sources: str) -> str:
        prompt = self._system_path.read_text(encoding="utf-8")
        return hashlib.sha256(f"{model}\n{prompt}\n{sources}".encode("utf-8")).hexdigest()

    def _rows(self, scope: str) -> list[tuple[int, bytes, str, float]]:
        return list(self._db.execute(
            "SELECT id, vec, completion, created_at FROM answers WHERE scope = ?", (scope,)))

    def _drop(self, ids: list[int]) -> None:
        if not ids:
            return
        self._db.executemany("DELETE FROM answers WHERE id = ?", [(i,) for i in ids])
        self._db.commit()

    @staticmethod
    def _completion(payload: str, latency_s: float) -> Completion:
        data = json.loads(payload)
        return Completion(
            found=data["found"],
            answer=data["answer"],
            citations=list(data["citations"]),
            prompt_tokens=data["prompt_tokens"],
            completion_tokens=data["completion_tokens"],
            cost_usd=0.0,
            latency_s=latency_s,
            cached=True,
        )

    @staticmethod
    def _open(path: Path) -> sqlite3.Connection:
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path)
        db.execute(
            "CREATE TABLE IF NOT EXISTS answers ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT,"
            "scope TEXT NOT NULL,"
            "vec BLOB NOT NULL,"
            "completion TEXT NOT NULL,"
            "created_at REAL NOT NULL)"
        )
        db.execute("CREATE INDEX IF NOT EXISTS answers_scope ON answers (scope)")
        return db


def open_answer_cache(
    embed: EmbedQuery,
    *,
    path: Path = ANSWER_CACHE,
    system_path: Path = SYSTEM_PROMPT,
    min_cosine: float = ANSWER_CACHE_MIN_COSINE,
    ttl_minutes: int | None = None,
) -> AnswerCache:
    """Build the cache used by `ask` and `rag-eval`."""
    return AnswerCache(
        path,
        embed,
        system_path=system_path,
        min_cosine=min_cosine,
        ttl_minutes=ANSWER_CACHE_TTL_MINUTES if ttl_minutes is None else ttl_minutes,
    )
