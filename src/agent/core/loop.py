"""The agent loop. Public API: `AgentLoop`.

`run` starts from the system prompt and the question. Before every model call it
asks `check_limits`. Before a tool runs, the same tool and parsed arguments may
already have run `max_repeats` times; one more stops with `max_repeats` and does
not run. A reply with no tool calls stops as `answer`. A limit stops with that
reason and a code-made partial answer: the limit name plus the tool text already
retrieved. That summary is not another model call. Every model call and every
tool call that runs is one step. The tool row keeps that call's attempt records.
Token totals and usd are recorded on the trace.

`price_in` and `price_out` are USD per million tokens. They only fill `trace.usd`.
"""

import json
from typing import Any

from src.agent.core.executor import Executor
from src.agent.core.limits import check_limits, repeat_blocked
from src.agent.domain.ports import Clock, LlmPort
from src.agent.domain.trace import StepRecord, ToolCallRecord, Trace
from src.agent.domain.types import Limits, Message, ToolCall


class AgentLoop:
    """One question in, one trace out. The constructor takes ports and config."""

    def __init__(
        self,
        llm: LlmPort,
        executor: Executor,
        specs: list[dict[str, Any]],
        system: str,
        clock: Clock,
        limits: Limits | None = None,
        price_in: float = 0.15,
        price_out: float = 0.60,
    ) -> None:
        self._llm = llm
        self._executor = executor
        self._specs = specs
        self._system = system
        self._clock = clock
        self._limits = limits or Limits()
        self._price_in = price_in
        self._price_out = price_out

    def run(self, question: str) -> Trace:
        """Model calls, tool calls that run, then an answer or a limit reason."""
        started = self._clock.now()
        messages = [
            Message(role="system", content=self._system),
            Message(role="user", content=question),
        ]
        steps: list[StepRecord] = []
        calls: list[ToolCallRecord] = []
        tokens_in = 0
        tokens_out = 0
        while True:
            reason = self._stop_reason(question, steps, calls, tokens_in, tokens_out, started)
            if reason is not None:
                summary = _partial(calls, reason)
                return self._finish(question, summary, reason, steps, calls, tokens_in, tokens_out, started)
            reply = self._llm.chat(messages, self._specs)
            tokens_in += reply.tokens_in
            tokens_out += reply.tokens_out
            model_step = len(steps) + 1
            steps.append(StepRecord(index=model_step, kind="model", name="llm"))
            if not reply.tool_calls:
                text = reply.content or ""
                return self._finish(question, text, "answer", steps, calls, tokens_in, tokens_out, started)
            messages.append(
                Message(role="assistant", content=reply.content or "", tool_calls=list(reply.tool_calls))
            )
            for call in reply.tool_calls:
                if repeat_blocked(calls, call.name, _parsed_args(call.arguments), self._limits.max_repeats):
                    summary = _partial(calls, "max_repeats")
                    return self._finish(
                        question, summary, "max_repeats", steps, calls, tokens_in, tokens_out, started
                    )
                record, text = _run_one(self._executor, self._clock, call, model_step)
                calls.append(record)
                steps.append(StepRecord(index=len(steps) + 1, kind="tool", name=call.name))
                messages.append(Message(role="tool", content=text, tool_call_id=call.id))

    def _stop_reason(
        self,
        question: str,
        steps: list[StepRecord],
        calls: list[ToolCallRecord],
        tokens_in: int,
        tokens_out: int,
        started: float,
    ) -> str | None:
        snapshot = self._finish(question, None, "", steps, calls, tokens_in, tokens_out, started)
        return check_limits(snapshot, self._limits, self._clock, started)

    def _finish(
        self,
        question: str,
        answer: str | None,
        stop: str,
        steps: list[StepRecord],
        calls: list[ToolCallRecord],
        tokens_in: int,
        tokens_out: int,
        started: float,
    ) -> Trace:
        return Trace(
            question=question,
            answer=answer,
            stop=stop,
            steps=steps,
            tool_calls=calls,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            usd=(tokens_in * self._price_in + tokens_out * self._price_out) / 1_000_000,
            seconds=self._clock.now() - started,
        )


def _run_one(executor: Executor, clock: Clock, call: ToolCall, step: int) -> tuple[ToolCallRecord, str]:
    before = clock.now()
    outcome, attempts = executor.execute(call)
    record = ToolCallRecord(
        step=step,
        name=call.name,
        args=_parsed_args(call.arguments),
        status=outcome.status,
        ms=int((clock.now() - before) * 1000),
        result=outcome.text,
        attempts=list(attempts),
    )
    return record, outcome.text


def _partial(calls: list[ToolCallRecord], reason: str) -> str:
    """Name the limit and quote each tool result. No model call."""
    lines = [f"Partial answer: stopped by {reason}."]
    if not calls:
        lines.append("No chunk text was retrieved.")
        return "\n".join(lines)
    lines.append("Retrieved chunks:")
    lines.extend(f"{call.name}: {call.result}" for call in calls)
    return "\n".join(lines)


def _parsed_args(raw: str) -> dict[str, Any]:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if isinstance(payload, dict):
        return payload
    return {}
