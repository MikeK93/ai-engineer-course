"""SSE output check. Public API: `finish_events`, `sse_event`.

No model call. A finished answer must be non-empty when `stop` is `answer`.
"""

_KINDS = frozenset({"token", "done", "error"})


def sse_event(kind: str, payload: dict) -> tuple[str, dict]:
    """One event. Any other kind is rejected."""
    if kind not in _KINDS:
        raise ValueError(kind)
    return kind, payload


def finish_events(stop: str, answer: str | None) -> list[tuple[str, dict]]:
    """One finished run as SSE events. An empty answer is the error path."""
    text = answer or ""
    if stop == "answer" and text:
        return [
            sse_event("token", {"text": text}),
            sse_event("done", {"stop": "answer", "answer": text}),
        ]
    return [sse_event("error", {"stop": stop, "answer": text})]
