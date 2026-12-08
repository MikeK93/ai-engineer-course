"""SSE playback for an answer that is already complete."""

import json


def _sse(kind: str, payload: dict) -> str:
    """One server-sent event. Only `token`, `done`, and `error` are allowed."""
    if kind not in {"token", "done", "error"}:
        raise ValueError(kind)
    return f"event: {kind}\ndata: {json.dumps(payload)}\n\n"


def _finished_answer_chunks(text: str) -> list[str]:
    """Word pieces of an answer that is already complete. Playback only."""
    parts = text.split(" ")
    last = len(parts) - 1
    chunks: list[str] = []
    for index, part in enumerate(parts):
        if index < last:
            chunks.append(part + " ")
        elif part:
            chunks.append(part)
    return chunks


def _playback(stop: str, answer: str | None):
    """SSE lines for a finished trace. Same shape as `POST /ask/stream`."""
    text = answer or ""
    if stop == "answer" and text:
        for piece in _finished_answer_chunks(text):
            yield _sse("token", {"text": piece})
        yield _sse("done", {"stop": "answer", "answer": text})
    else:
        yield _sse("error", {"stop": stop, "answer": text})
