"""The agent loop. Public API: `AgentLoop`, `Session`.

`run(question, session=None, *, extra_context=None)` builds the prompt via
`build_messages` when a `Session` is passed (system, memory block, optional
extra context, history, question). Without a session it stays system + optional
extra context + question. `extra_context` is prompt-only; Trace and history keep
the raw question. Before every model call it asks `check_limits`.
Before a tool runs, the same tool and parsed arguments may already have run
`max_repeats` times; one more stops with `max_repeats` and does not run. A reply
with no tool calls stops as `answer`. A limit stops with that reason and a
code-made partial answer: the limit name plus the tool text already retrieved.
That summary is not another model call.

A side effect the guard must ask about stops as `confirm`. The last step is that
call, and `pending` holds it. `resume` takes yes or no and continues the same
loop. Yes runs the tool. No records the guard's refusal. The model loop then
continues until an answer, another confirm pause, or a limit.

Search results are wrapped as untrusted data. Before accepting an answer, the
citation critic may force one retry; a second bad answer is returned with
`unverified=True`. Evidence comes only from tools the executor marks with an
evidence model (composition root sets that from `provides_evidence`).

Every model call, confirm pause, and tool call that runs is one step. The tool
row keeps that call's attempt records. Token totals and usd are recorded on the
trace.

`price_in` and `price_out` are USD per million tokens. They only fill `trace.usd`.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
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
from src.agent.domain.evidence import Evidence
from src.agent.domain.ports import Clock, LlmPort
from src.agent.domain.trace import AttemptRecord, StepRecord, ToolCallRecord, Trace
from src.agent.domain.types import Limits, LlmReply, Message, PendingCall, ToolCall, ToolOutcome

ArgDefaultsBinder = Callable[[Mapping[str, str]], ArgDefaults | None]


@dataclass
class Session:
    """Short-term history plus optional long-term `Memory` for one conversation."""

    history: list[Message] = field(default_factory=list)
    memory: Memory | None = None


class AgentLoop:
    """One question in, one trace out. `resume` continues a confirm pause."""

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
        self.pending: PendingCall | None = None
        self._pending_tool: ToolCall | None = None
        self._question = ""
        self._session: Session | None = None
        self._messages: list[Message] = []
        self._steps: list[StepRecord] = []
        self._calls: list[ToolCallRecord] = []
        self._asked: list[dict[str, Any]] = []
        self._tokens_in = 0
        self._tokens_out = 0
        self._started = 0.0
        self._queue: list[ToolCall] = []
        self._model_step = 0
        self._evidence = Evidence()
        self._critic_retries = 0
        self._unverified = False
        self._untrusted_injection_seen = False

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
    ) -> Trace:
        """Async `run` through `llm.astream`. `ttft_ms` is the first content delta."""
        self._open(question, session, extra_context)
        before = self._clock.now()
        reply: LlmReply | None = None
        async for item in self._llm.astream(self._messages, self._specs):
            if isinstance(item, str):
                if self._ttft_ms is None:
                    self._ttft_ms = int((self._clock.now() - before) * 1000)
                continue
            reply = item
        done = self._take_reply(reply, before)
        if done is not None:
            return done
        return await self._adrive()

    def _open(
        self,
        question: str,
        session: Session | None,
        extra_context: str | None,
    ) -> None:
        self._question = question
        self._session = session
        self._started = self._clock.now()
        context = (extra_context or "").strip()
        if session is None:
            self._messages = [Message(role="system", content=self._system)]
            if context:
                self._messages.append(Message(role="system", content=context))
            self._messages.append(Message(role="user", content=question))
        else:
            mem = ""
            if session.memory is not None:
                mem = memory_block(
                    session.memory.profile(),
                    session.memory.feedback_rules(),
                    session.memory.recent_episodes(),
                )
            self._messages, _dropped = build_messages(
                self._system,
                mem,
                session.history,
                question,
                self._budget,
                extra_context=context,
            )
        self._steps = []
        self._calls = []
        self._asked = []
        self._tokens_in = 0
        self._tokens_out = 0
        self.pending = None
        self._pending_tool = None
        self._queue = []
        self._model_step = 0
        self._evidence = Evidence()
        self._critic_retries = 0
        self._unverified = False
        self._untrusted_injection_seen = False
        self._ttft_ms = None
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
        pending = self.pending
        call = self._pending_tool
        if pending is None or call is None:
            raise RuntimeError("no pending call")
        self.pending = None
        self._pending_tool = None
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
        call = self._pending_tool
        if self.pending is None or call is None:
            raise RuntimeError("no pending call")
        self.pending = None
        self._pending_tool = None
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
            reply = self._llm.chat(self._messages, self._specs)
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
            reply = await self._llm.achat(self._messages, self._specs)
            done = self._take_reply(reply, before)
            if done is not None:
                return done

    def _limit_stop(self) -> Trace | None:
        reason = self._stop_reason()
        if reason is None:
            return None
        return self._finish(_partial(self._calls, reason), reason)

    def _take_reply(self, reply: LlmReply, before: float) -> Trace | None:
        self._tokens_in += reply.tokens_in
        self._tokens_out += reply.tokens_out
        self._model_step = len(self._steps) + 1
        self._steps.append(
            StepRecord(
                index=self._model_step,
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
                    if self._critic_retries == 0:
                        self._critic_retries = 1
                        self._messages.append(Message(role="assistant", content=answer))
                        self._messages.append(Message(role="user", content=verdict))
                        return None
                    self._unverified = True
            return self._finish(answer, "answer")
        self._messages.append(
            Message(role="assistant", content=reply.content or "", tool_calls=list(reply.tool_calls))
        )
        self._queue = list(reply.tool_calls)
        return None

    def _drain(self) -> Trace | None:
        while self._queue:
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
        while self._queue:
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
        call = self._queue.pop(0)
        prepared = self._executor.prepare(call)
        effective = prepared if isinstance(prepared, dict) else _parsed_args(call.arguments)
        if isinstance(prepared, dict) and repeat_blocked(
            self._calls, call.name, effective, self._limits.max_repeats
        ):
            self._queue.clear()
            return call, effective, self._finish(_partial(self._calls, "max_repeats"), "max_repeats")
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
            self.pending = outcome
            self._pending_tool = call
            self._asked.append({"tool": outcome.name, "args": dict(outcome.args)})
            self._steps.append(
                StepRecord(
                    index=len(self._steps) + 1,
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
            if call.name == "search_corpus" and reject_prompt_injection(text):
                self._untrusted_injection_seen = True
        self._calls.append(
            ToolCallRecord(
                step=self._model_step,
                name=call.name,
                args=dict(args) if args is not None else _parsed_args(call.arguments),
                status=status,
                ms=int((self._clock.now() - before) * 1000),
                result=text,
                transport=self._transports.get(call.name),
                attempts=list(attempts),
            )
        )
        self._steps.append(StepRecord(index=len(self._steps) + 1, kind="tool", name=call.name))
        self._messages.append(Message(role="tool", content=display, tool_call_id=call.id))

    def _stop_reason(self) -> str | None:
        snapshot = self._finish(None, "")
        return check_limits(snapshot, self._limits, self._clock, self._started)

    def _finish(self, answer: str | None, stop: str) -> Trace:
        if self._session is not None and stop == "answer" and answer is not None:
            self._session.history.append(Message(role="user", content=self._question))
            self._session.history.append(Message(role="assistant", content=answer))
        return Trace(
            question=self._question,
            answer=answer,
            stop=stop,
            steps=list(self._steps),
            tool_calls=list(self._calls),
            confirm_asked=[dict(item) for item in self._asked],
            tokens_in=self._tokens_in,
            tokens_out=self._tokens_out,
            usd=(self._tokens_in * self._price_in + self._tokens_out * self._price_out) / 1_000_000,
            seconds=self._clock.now() - self._started,
            unverified=self._unverified,
            ttft_ms=self._ttft_ms,
            untrusted_injection_seen=self._untrusted_injection_seen,
        )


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
