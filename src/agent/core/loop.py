"""The agent loop. Public API: `AgentLoop`, `Session`.

`run(question, session=None, *, extra_context=None)` builds the prompt via
`build_messages` when a `Session` is passed (system, memory block, optional
extra context, history, question). Without a session it stays system + optional
extra context + question. `extra_context` is prompt-only; Trace and history keep
the raw question. Before every model call it asks `check_limits`.
Before a tool runs, the same tool and parsed arguments may already have run
`max_repeats` times; one more stops with `max_repeats` and does not run. A call
that fails validation and repeats the same arguments does not run either: the
loop stops as `answer` with a code-made question for the missing fields. A reply
with no tool calls stops as `answer`. A limit stops with that reason and a
code-made partial answer: the limit name plus the tool text already retrieved.
That summary is not another model call.

A side effect the guard must ask about stops as `confirm`. The last step is that
call, and `pending` holds it. `resume` takes yes or no and continues the same
loop. Yes runs the tool. No records the guard's refusal. The model loop then
continues until an answer, another confirm pause, or a limit.

Untrusted tool results are wrapped as data and scanned with `reject_prompt_injection`.
A match appends `UNTRUSTED_INJECTION_MARKER` to the trace. Before accepting an answer, the
citation critic may force one retry; a second bad answer is returned with
`unverified=True`. Evidence comes only from tools the executor marks with an
evidence model (composition root sets that from `provides_evidence`).

Every model call, confirm pause, and tool call that runs is one step. The tool
row keeps that call's attempt records. Token totals and usd are recorded on the
trace.

`price_in` and `price_out` are USD per million tokens. They only fill `trace.usd`.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from src.agent.core.context import build_messages, memory_block
from src.agent.core.critic import CriticMessages, critic, load_critic_messages
from src.agent.core.evidence import extract_evidence
from src.agent.core.executor import ArgDefaults, Executor
from src.agent.core.guard import Guard
from src.agent.core.injection import reject_prompt_injection
from src.agent.core.limits import check_limits, repeat_blocked
from src.agent.core.memory import Memory
from src.agent.core.untrusted import wrap_untrusted
from src.agent.domain.checkpoint import EvidenceSnapshot, LoopCheckpoint
from src.agent.domain.evidence import Evidence
from src.agent.domain.ports import Clock, LlmPort
from src.agent.domain.stream import DraftClear, DraftDelta, StreamEvent, ToolEnded, ToolStarted
from src.agent.domain.trace import (
    UNTRUSTED_INJECTION_MARKER,
    AttemptRecord,
    StepRecord,
    ToolCallRecord,
    Trace,
)
from src.agent.domain.types import Limits, LlmReply, Message, PendingCall, ToolCall, ToolOutcome

ArgDefaultsBinder = Callable[[Mapping[str, str]], ArgDefaults | None]


@dataclass
class Session:
    """Short-term history plus optional long-term `Memory` for one conversation."""

    history: list[Message] = field(default_factory=list)
    memory: Memory | None = None


@dataclass
class _PendingState:
    """Confirm pause, the tool call that is waiting, and calls not yet run."""

    call: PendingCall | None = None
    tool: ToolCall | None = None
    queue: list[ToolCall] = field(default_factory=list)


@dataclass
class _Usage:
    """Token totals, clock start, and the step index of the last model call."""

    tokens_in: int = 0
    tokens_out: int = 0
    started: float = 0.0
    model_step: int = 0


@dataclass
class _RunFlags:
    """Critic retries, an unverified answer, and markers seen during the run."""

    unverified: bool = False
    critic_retries: int = 0
    markers: list[str] = field(default_factory=list)


@dataclass
class _Turn:
    """The question, the optional session, and the messages sent to the model."""

    question: str = ""
    session: Session | None = None
    messages: list[Message] = field(default_factory=list)


@dataclass
class _Rows:
    """Steps, tool rows, and confirm prompts copied onto the trace."""

    steps: list[StepRecord] = field(default_factory=list)
    calls: list[ToolCallRecord] = field(default_factory=list)
    asked: list[dict[str, Any]] = field(default_factory=list)


class AgentLoop:
    """One question in, one trace out. `resume` continues a confirm pause.

    `astream` yields live progress for every model turn. The finished run is
    `trace`, not an event. `run` and `arun` still call `chat` and `achat`.
    """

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
        transports: Mapping[str, str] | None = None,
        use_critic: bool = True,
        critic_messages: CriticMessages | None = None,
        budget: int | None = 1500,
        bind_arg_defaults: ArgDefaultsBinder | None = None,
    ) -> None:
        self._llm = llm
        self._executor = executor
        self._specs = specs
        self._system = system
        self._clock = clock
        self._limits = limits or Limits()
        self._price_in = price_in
        self._price_out = price_out
        self._transports = dict(transports or {})
        self._use_critic = use_critic
        self._critic_messages = critic_messages
        self._budget = budget
        self._bind_arg_defaults = bind_arg_defaults
        self._pending = _PendingState()
        self._usage = _Usage()
        self._flags = _RunFlags()
        self._turn = _Turn()
        self._rows = _Rows()
        self._evidence = Evidence()
        self._ttft_ms: int | None = None
        self._trace: Trace | None = None

    @property
    def pending(self) -> PendingCall | None:
        """Side effect waiting for confirm, or None when the loop is not paused."""
        return self._pending.call

    @property
    def trace(self) -> Trace | None:
        """Finished run. None when a live stream stops for failure or cancellation."""
        return self._trace

    def export_checkpoint(self) -> LoopCheckpoint:
        """Snapshot for a confirm pause. The caller stores it; this loop may be dropped."""
        evidence = self._evidence
        return LoopCheckpoint(
            question=self._turn.question,
            messages=list(self._turn.messages),
            pending_call=self._pending.call,
            pending_tool=self._pending.tool,
            queue=list(self._pending.queue),
            tokens_in=self._usage.tokens_in,
            tokens_out=self._usage.tokens_out,
            model_step=self._usage.model_step,
            unverified=self._flags.unverified,
            critic_retries=self._flags.critic_retries,
            markers=list(self._flags.markers),
            evidence=EvidenceSnapshot(
                chunk_ids=sorted(evidence.chunk_ids),
                labels=dict(evidence.labels),
                order=list(evidence.order),
            ),
            steps=list(self._rows.steps),
            tool_calls=list(self._rows.calls),
            confirm_asked=[dict(item) for item in self._rows.asked],
            ttft_ms=self._ttft_ms,
        )

    def restore(self, checkpoint: LoopCheckpoint) -> None:
        """Load a pause. Keeps token and step counters; resets the clock start."""
        snap = checkpoint.evidence
        self._pending = _PendingState(
            call=checkpoint.pending_call,
            tool=checkpoint.pending_tool,
            queue=list(checkpoint.queue),
        )
        self._usage = _Usage(
            tokens_in=checkpoint.tokens_in,
            tokens_out=checkpoint.tokens_out,
            started=self._clock.now(),
            model_step=checkpoint.model_step,
        )
        self._flags = _RunFlags(
            unverified=checkpoint.unverified,
            critic_retries=checkpoint.critic_retries,
            markers=list(checkpoint.markers),
        )
        self._turn = _Turn(
            question=checkpoint.question,
            session=None,
            messages=list(checkpoint.messages),
        )
        self._rows = _Rows(
            steps=list(checkpoint.steps),
            calls=list(checkpoint.tool_calls),
            asked=[dict(item) for item in checkpoint.confirm_asked],
        )
        self._evidence = Evidence(
            chunk_ids=frozenset(snap.chunk_ids),
            labels=dict(snap.labels),
            order=tuple(snap.order),
        )
        self._ttft_ms = checkpoint.ttft_ms
        self._trace = None
        self._bind_arg_defaults_for(None)

    def run(
        self,
        question: str,
        session: Session | None = None,
        *,
        extra_context: str | None = None,
    ) -> Trace:
        """Model calls and tool calls, then an answer, a confirm pause, or a limit.

        `extra_context` is assembled into the prompt only (system message). It is
        never stored as `Trace.question` or on `Session.history`. Callers that
        inject retrieved text must wrap it with `wrap_untrusted` first.
        """
        self._open(question, session, extra_context)
        return self._drive()

    async def arun(
        self,
        question: str,
        session: Session | None = None,
        *,
        extra_context: str | None = None,
    ) -> Trace:
        """Async `run`. Awaits `achat` and `aexecute`. Does not thread the whole turn."""
        self._open(question, session, extra_context)
        return await self._adrive()

    async def astream(
        self,
        question: str,
        session: Session | None = None,
        *,
        extra_context: str | None = None,
    ) -> AsyncIterator[StreamEvent]:
        """Live progress for one question. Every model turn uses `llm.astream`.

        `ttft_ms` is the first content delta. The finished `Trace` is `trace`.
        Caller cancellation closes the model stream and cancels an in-flight tool.
        It is not a provider failure and does not commit an answer.
        """
        self._open(question, session, extra_context)
        draft = False
        tool_task: asyncio.Task | None = None
        try:
            while True:
                while self._pending.queue:
                    call, effective, blocked = self._pop_call()
                    if blocked is not None:
                        if draft:
                            draft = False
                            yield DraftClear()
                        self._trace = blocked
                        return
                    before_tool = self._clock.now()
                    tool_task = asyncio.create_task(self._executor.aexecute(call))
                    # shortcut: one loop turn finishes a guard pause (it returns
                    # before any await). A call that reaches the tool is still pending.
                    await asyncio.sleep(0)
                    if tool_task.done():
                        outcome, attempts = tool_task.result()
                        tool_task = None
                        paused = self._accept_tool(call, outcome, attempts, before_tool, effective)
                        if paused is not None:
                            if draft:
                                draft = False
                                yield DraftClear()
                            self._trace = paused
                            return
                        continue
                    yield ToolStarted(id=call.id, name=call.name)
                    try:
                        outcome, attempts = await tool_task
                    finally:
                        running = tool_task
                        tool_task = None
                        if running is not None and not running.done():
                            await _cancel_task(running)
                    if isinstance(outcome, PendingCall):
                        paused = self._accept_tool(call, outcome, attempts, before_tool, effective)
                        self._trace = paused
                        return
                    self._accept_tool(call, outcome, attempts, before_tool, effective)
                    status = outcome.status if isinstance(outcome, ToolOutcome) else "error"
                    detail = _tool_stream_detail(call.name, outcome)
                    yield ToolEnded(id=call.id, name=call.name, status=status, detail=detail)
                stopped = self._limit_stop()
                if stopped is not None:
                    if draft:
                        draft = False
                        yield DraftClear()
                    self._trace = stopped
                    return
                before = self._clock.now()
                reply: LlmReply | None = None
                model = self._llm.astream(self._turn.messages, self._specs)
                try:
                    while True:
                        try:
                            item = await anext(model)
                        except StopAsyncIteration:
                            break
                        if isinstance(item, str):
                            if not item:
                                continue
                            if self._ttft_ms is None:
                                self._ttft_ms = int((self._clock.now() - before) * 1000)
                            draft = True
                            yield DraftDelta(text=item)
                            continue
                        reply = item
                        break
                finally:
                    await _aclose(model)
                if reply is None:
                    raise RuntimeError("model stream ended without a reply")
                done = self._take_reply(reply, before)
                if done is not None:
                    self._trace = done
                    return
                if draft:
                    draft = False
                    yield DraftClear()
        except Exception:
            if draft:
                draft = False
                yield DraftClear()
            raise
        finally:
            running = tool_task
            tool_task = None
            if running is not None and not running.done():
                await _cancel_task(running)

    def _open(
        self,
        question: str,
        session: Session | None,
        extra_context: str | None,
    ) -> None:
        self._pending = _PendingState()
        self._usage = _Usage(started=self._clock.now())
        self._flags = _RunFlags()
        self._rows = _Rows()
        self._evidence = Evidence()
        self._ttft_ms = None
        self._trace = None
        context = (extra_context or "").strip()
        if session is None:
            messages = [Message(role="system", content=self._system)]
            if context:
                messages.append(Message(role="system", content=context))
            messages.append(Message(role="user", content=question))
        else:
            mem = ""
            if session.memory is not None:
                mem = memory_block(
                    session.memory.profile(),
                    session.memory.feedback_rules(),
                    session.memory.recent_episodes(),
                )
            messages, _dropped = build_messages(
                self._system,
                mem,
                session.history,
                question,
                self._budget,
                extra_context=context,
            )
        self._turn = _Turn(question=question, session=session, messages=messages)
        self._bind_arg_defaults_for(session)

    def _bind_arg_defaults_for(self, session: Session | None) -> None:
        """Install composition-supplied arg defaults for this turn's memory profile."""
        if self._bind_arg_defaults is None:
            self._executor.set_arg_defaults(None)
            return
        profile = session.memory.profile() if session is not None and session.memory is not None else {}
        self._executor.set_arg_defaults(self._bind_arg_defaults(profile))

    def resume(self, allowed: bool) -> Trace:
        """Continue after `confirm`. Yes runs the tool. No records the refusal."""
        pending = self._pending.call
        call = self._pending.tool
        if pending is None or call is None:
            raise RuntimeError("no pending call")
        self._pending.call = None
        self._pending.tool = None
        prepared = self._executor.prepare(call)
        effective = prepared if isinstance(prepared, dict) else _parsed_args(call.arguments)
        before = self._clock.now()
        if allowed:
            outcome, attempts = self._executor.perform(call)
        else:
            outcome = ToolOutcome(text=Guard.refusal(call.name), status="blocked")
            attempts = []
        self._record(call, outcome, attempts, before, args=effective)
        return self._drive()

    async def aresume(self, allowed: bool) -> Trace:
        """Async `resume`. Yes awaits `aperform`."""
        call, effective, before = self._take_pending()
        if allowed:
            outcome, attempts = await self._executor.aperform(call)
        else:
            outcome = ToolOutcome(text=Guard.refusal(call.name), status="blocked")
            attempts = []
        self._record(call, outcome, attempts, before, args=effective)
        return await self._adrive()

    def _take_pending(self) -> tuple[ToolCall, dict[str, Any], float]:
        call = self._pending.tool
        if self._pending.call is None or call is None:
            raise RuntimeError("no pending call")
        self._pending.call = None
        self._pending.tool = None
        prepared = self._executor.prepare(call)
        effective = prepared if isinstance(prepared, dict) else _parsed_args(call.arguments)
        return call, effective, self._clock.now()

    def _drive(self) -> Trace:
        while True:
            paused = self._drain()
            if paused is not None:
                return paused
            stopped = self._limit_stop()
            if stopped is not None:
                return stopped
            before = self._clock.now()
            reply = self._llm.chat(self._turn.messages, self._specs)
            done = self._take_reply(reply, before)
            if done is not None:
                return done

    async def _adrive(self) -> Trace:
        while True:
            paused = await self._adrain()
            if paused is not None:
                return paused
            stopped = self._limit_stop()
            if stopped is not None:
                return stopped
            before = self._clock.now()
            reply = await self._llm.achat(self._turn.messages, self._specs)
            done = self._take_reply(reply, before)
            if done is not None:
                return done

    def _limit_stop(self) -> Trace | None:
        reason = self._stop_reason()
        if reason is None:
            return None
        return self._finish(_partial(self._rows.calls, reason), reason)

    def _take_reply(self, reply: LlmReply, before: float) -> Trace | None:
        self._usage.tokens_in += reply.tokens_in
        self._usage.tokens_out += reply.tokens_out
        self._usage.model_step = len(self._rows.steps) + 1
        self._rows.steps.append(
            StepRecord(
                index=self._usage.model_step,
                kind="model",
                name="llm",
                ms=int((self._clock.now() - before) * 1000),
            )
        )
        if not reply.tool_calls:
            answer = reply.content or ""
            if self._use_critic:
                texts = self._critic_messages or load_critic_messages()
                verdict = critic(answer, self._evidence, messages=texts)
                if verdict is not None:
                    if self._flags.critic_retries == 0:
                        self._flags.critic_retries = 1
                        self._turn.messages.append(Message(role="assistant", content=answer))
                        self._turn.messages.append(Message(role="user", content=verdict))
                        return None
                    self._flags.unverified = True
            return self._finish(answer, "answer")
        self._turn.messages.append(
            Message(role="assistant", content=reply.content or "", tool_calls=list(reply.tool_calls))
        )
        self._pending.queue = list(reply.tool_calls)
        return None

    def _drain(self) -> Trace | None:
        while self._pending.queue:
            call, effective, blocked = self._pop_call()
            if blocked is not None:
                return blocked
            before = self._clock.now()
            outcome, attempts = self._executor.execute(call)
            paused = self._accept_tool(call, outcome, attempts, before, effective)
            if paused is not None:
                return paused
        return None

    async def _adrain(self) -> Trace | None:
        while self._pending.queue:
            call, effective, blocked = self._pop_call()
            if blocked is not None:
                return blocked
            before = self._clock.now()
            outcome, attempts = await self._executor.aexecute(call)
            paused = self._accept_tool(call, outcome, attempts, before, effective)
            if paused is not None:
                return paused
        return None

    def _pop_call(self) -> tuple[ToolCall, dict[str, Any], Trace | None]:
        call = self._pending.queue.pop(0)
        prepared = self._executor.prepare(call)
        effective = prepared if isinstance(prepared, dict) else _parsed_args(call.arguments)
        if isinstance(prepared, dict):
            if repeat_blocked(self._rows.calls, call.name, effective, self._limits.max_repeats):
                self._pending.queue.clear()
                return call, effective, self._finish(_partial(self._rows.calls, "max_repeats"), "max_repeats")
        elif repeat_blocked(self._rows.calls, call.name, effective, 1):
            # The model saw this validation error and sent the same arguments again.
            # Only the user can supply what is missing, so hand control back.
            self._pending.queue.clear()
            return call, effective, self._finish(_ask_user(call.name, prepared.text), "answer")
        return call, effective, None

    def _accept_tool(
        self,
        call: ToolCall,
        outcome: ToolOutcome | PendingCall | None,
        attempts: list[AttemptRecord],
        before: float,
        effective: dict[str, Any],
    ) -> Trace | None:
        if isinstance(outcome, PendingCall):
            self._pending.call = outcome
            self._pending.tool = call
            self._rows.asked.append({"tool": outcome.name, "args": dict(outcome.args)})
            self._rows.steps.append(
                StepRecord(
                    index=len(self._rows.steps) + 1,
                    kind="confirm",
                    name=outcome.name,
                    args=dict(outcome.args),
                )
            )
            return self._finish(None, "confirm")
        self._record(call, outcome, attempts, before, args=effective)
        return None

    def _record(
        self,
        call: ToolCall,
        outcome: ToolOutcome | None,
        attempts: list[AttemptRecord],
        before: float,
        *,
        args: dict[str, Any] | None = None,
    ) -> None:
        text = "" if outcome is None else outcome.text
        status = "error" if outcome is None else outcome.status
        display = text
        got_evidence = False
        if status == "ok":
            model = self._executor.evidence_model(call.name)
            if model is not None:
                extracted = extract_evidence(text, model)
                if extracted is not None:
                    self._evidence = self._evidence.merge(extracted)
                    got_evidence = True
            if self._executor.untrusted(call.name) or got_evidence:
                display = wrap_untrusted(text)
            if self._executor.untrusted(call.name) and reject_prompt_injection(text):
                if UNTRUSTED_INJECTION_MARKER not in self._flags.markers:
                    self._flags.markers.append(UNTRUSTED_INJECTION_MARKER)
        self._rows.calls.append(
            ToolCallRecord(
                step=self._usage.model_step,
                name=call.name,
                args=dict(args) if args is not None else _parsed_args(call.arguments),
                status=status,
                ms=int((self._clock.now() - before) * 1000),
                result=text,
                transport=self._transports.get(call.name),
                attempts=list(attempts),
            )
        )
        self._rows.steps.append(StepRecord(index=len(self._rows.steps) + 1, kind="tool", name=call.name))
        self._turn.messages.append(Message(role="tool", content=display, tool_call_id=call.id))

    def _stop_reason(self) -> str | None:
        snapshot = self._finish(None, "")
        return check_limits(snapshot, self._limits, self._clock, self._usage.started)

    def _finish(self, answer: str | None, stop: str) -> Trace:
        session = self._turn.session
        if session is not None and stop == "answer" and answer is not None:
            session.history.append(Message(role="user", content=self._turn.question))
            session.history.append(Message(role="assistant", content=answer))
        usage = self._usage
        return Trace(
            question=self._turn.question,
            answer=answer,
            stop=stop,
            steps=list(self._rows.steps),
            tool_calls=list(self._rows.calls),
            confirm_asked=[dict(item) for item in self._rows.asked],
            tokens_in=usage.tokens_in,
            tokens_out=usage.tokens_out,
            usd=(usage.tokens_in * self._price_in + usage.tokens_out * self._price_out) / 1_000_000,
            seconds=self._clock.now() - usage.started,
            unverified=self._flags.unverified,
            ttft_ms=self._ttft_ms,
            markers=list(self._flags.markers),
        )


def _pause_cancellation() -> int:
    task = asyncio.current_task()
    if task is None:
        return 0
    absorbed = 0
    while task.cancelling():
        task.uncancel()
        absorbed += 1
    return absorbed


def _resume_cancellation(absorbed: int) -> None:
    if not absorbed:
        return
    task = asyncio.current_task()
    if task is None:
        return
    for _ in range(absorbed):
        task.cancel()


async def _aclose(source: object) -> None:
    close = getattr(source, "aclose", None)
    if close is None:
        return
    absorbed = _pause_cancellation()
    try:
        result = close()
        if result is None:
            return
        try:
            await result
        except (asyncio.CancelledError, GeneratorExit):
            raise
        except Exception:
            return
    finally:
        _resume_cancellation(absorbed)


async def _cancel_task(task: asyncio.Task) -> None:
    if task.done():
        return
    absorbed = _pause_cancellation()
    task.cancel()
    try:
        await task
    except (asyncio.CancelledError, Exception):
        return
    finally:
        _resume_cancellation(absorbed)


def _tool_stream_detail(name: str, outcome: object) -> str | None:
    if name != "remember" or not isinstance(outcome, ToolOutcome):
        return None
    text = outcome.text.strip()
    if not text or text.startswith("ERROR:"):
        return None
    return text


def _partial(calls: list[ToolCallRecord], reason: str) -> str:
    """Name the limit and quote each tool result. No model call."""
    lines = [f"Partial answer: stopped by {reason}."]
    if not calls:
        lines.append("No chunk text was retrieved.")
        return "\n".join(lines)
    lines.append("Retrieved chunks:")
    lines.extend(f"{call.name}: {call.result}" for call in calls)
    return "\n".join(lines)


def _ask_user(tool: str, error: str) -> str:
    """Code-made question for a call that keeps failing validation. No model call."""
    detail = error.removeprefix("ERROR:").strip()
    return f"I can't run {tool} yet: {detail}. Could you give me the missing information?"


def _parsed_args(raw: str) -> dict[str, Any]:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if isinstance(payload, dict):
        return payload
    return {}
