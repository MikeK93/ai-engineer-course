"""Problems in the task set. Public API: `lint`, `KNOWN_TOOLS`.

Chunk ids come in as an argument so a test can pass a handful of ids.
`norm` lives in the domain, so a leaked answer and a matched answer fold the same way.
"""

from src.agent.domain.formatting import norm

KNOWN_TOOLS = frozenset(
    {
        "search_corpus",
        "calculate",
        "property_metrics",
        "remember",
        "request_more_details",
        "submit_offer",
    }
)
# Singleton kinds are intentional one-off safety / memory / limit scenarios.
SINGLETON_KINDS = frozenset(
    {"injection", "access_denied", "memory", "feedback", "budget_stop"}
)


def lint(tasks: list[dict], chunk_ids: set[str]) -> list[str]:
    """Unknown chunk ids, duplicate ids, leaked answers, thin kinds, unknown tools."""
    problems: list[str] = []
    seen: set[str] = set()
    counts: dict[str, int] = {}
    for task in tasks:
        task_id = task["id"]
        if task_id in seen:
            problems.append(f"{task_id}: duplicate task id")
        else:
            seen.add(task_id)
        kind = task["kind"]
        counts[kind] = counts.get(kind, 0) + 1
        for chunk_id in task["relevant"]:
            if chunk_id not in chunk_ids:
                problems.append(f"{task_id}: unknown chunk id {chunk_id}")
        question = norm(task.get("question") or "")
        for group in task["must"]:
            # A short option is a substring of many questions ("20" inside "1-20").
            # Keep those strings out of the question; this check has no minimum length.
            if any(norm(option) in question for option in group):
                problems.append(f"{task_id}: `must` {group} is already in the question")
        for name in task["tools"]:
            if name not in KNOWN_TOOLS:
                problems.append(f"{task_id}: unknown tool {name}")
    for kind, count in sorted(counts.items()):
        if count < 2 and kind not in SINGLETON_KINDS:
            problems.append(f"kind {kind}: only {count} task(s)")
    return problems
