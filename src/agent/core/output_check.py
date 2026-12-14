"""SSE event contract. Public API: `finish_events`, `sse_event`.

No model call and no HTTP framing. A finished answer must be non-empty when
`stop` is `answer`. A completed run ends as one `done`. `unavailable` and
`error` are terminal failures.
"""

_KINDS = frozenset(
    {"draft_delta", "draft_clear", "tool_start", "tool_result", "done", "error"}
)
_FAILURES = frozenset({"unavailable", "error"})


def sse_event(kind: str, payload: dict) -> tuple[str, dict]:
    """One event. Any other kind is rejected."""
    if kind not in _KINDS:
        raise ValueError(kind)
    return kind, payload


def finish_events(
    stop: str,
    answer: str | None,
    *,
    unverified: bool = False,
    cached: bool = False,
) -> list[tuple[str, dict]]:
    """Terminal event for a finished run. An empty answer is the error path."""
    text = answer or ""
    if stop == "answer" and not text:
        return [sse_event("error", {"stop": stop, "answer": ""})]
    if stop in _FAILURES:
        return [sse_event("error", {"stop": stop, "answer": None})]
    return [
        sse_event(
            "done",
            {
                "stop": stop,
                "answer": answer,
                "unverified": unverified,
                "cached": cached,
            },
        )
    ]
