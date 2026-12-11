"""Run a multi-question job from its Redis record. Public API: `run_job`, `project_job`."""

from __future__ import annotations

from src.agent.adapters.job_store import get, update
from src.agent.app.http.utils.deps import _agent, _guard_question
from src.agent.domain.checkpoint import LoopCheckpoint


def _trace_item(trace) -> dict:
    item = {"stop": trace.stop, "answer": trace.answer}
    if trace.tool_calls:
        item["tool_status"] = trace.tool_calls[-1].status
    return item


def project_job(record: dict) -> dict:
    """Client view of a job. Omits questions, checkpoint, and effect_started."""
    status = record.get("status")
    pending_tool = record.get("pending_tool") if status == "needs_confirm" else None
    decision = record.get("decision") if status == "needs_confirm" else None
    return {
        "id": record["id"],
        "kind": record["kind"],
        "status": status,
        "processed": record.get("processed", 0),
        "total": record.get("total", 0),
        "result": record.get("result"),
        "error": record.get("error"),
        "pending_tool": pending_tool,
        "decision": decision,
    }


async def _resume_paused(redis, env, llm, mcp, job_id: str, record: dict) -> dict | None:
    """Finish a needs_confirm pause when decision is set. Returns the record, or None to stop."""
    decision = record.get("decision")
    if not decision:
        return None
    if record.get("effect_started"):
        return await update(
            redis,
            job_id,
            status="error",
            error="side effect already started",
        )
    allowed = decision == "allow"
    if allowed:
        await update(redis, job_id, effect_started=True)
    checkpoint = LoopCheckpoint.model_validate(record["checkpoint"])
    agent = _agent(llm, env, mcp)
    trace = await agent.aresume_checkpoint(checkpoint, allowed)
    results = list(record.get("result") or [])
    results.append(_trace_item(trace))
    processed = int(record.get("processed") or len(results))
    return await update(
        redis,
        job_id,
        status="running",
        processed=processed,
        result=results,
        checkpoint=None,
        pending_tool=None,
        decision=None,
        effect_started=False,
    )


async def run_job(redis, env, llm, mcp, job_id: str) -> None:
    """Load the record, resume a confirm if needed, then run remaining questions."""
    record = await get(redis, job_id)
    if record is None:
        return
    if record.get("status") == "needs_confirm":
        record = await _resume_paused(redis, env, llm, mcp, job_id, record)
        if record is None or record.get("status") == "error":
            return
    questions = list(record.get("questions") or [])
    results = list(record.get("result") or [])
    await update(redis, job_id, status="running")
    for index, question in enumerate(questions, start=1):
        if index <= len(results):
            continue
        try:
            agent = _agent(llm, env, mcp)
            trace = await agent.arun(_guard_question(question))
        except Exception as exc:
            results.append({"error": str(exc)})
            await update(redis, job_id, processed=index, result=results)
            continue
        if trace.stop == "confirm":
            pending = agent.pending
            checkpoint = agent.export_checkpoint()
            await update(
                redis,
                job_id,
                status="needs_confirm",
                processed=index,
                result=results,
                checkpoint=checkpoint.model_dump(),
                pending_tool={"name": pending.name, "args": dict(pending.args)} if pending else None,
                decision=None,
                effect_started=False,
            )
            return
        results.append(_trace_item(trace) if trace.stop == "answer" else {"error": trace.stop, "stop": trace.stop})
        await update(redis, job_id, processed=index, result=results)
    await update(redis, job_id, status="done", result=results)
