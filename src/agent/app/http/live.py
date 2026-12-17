"""One SSE lifecycle for both ask routes. Public API: `live_events`, `Spend`.

Maps domain events, emits one terminal frame, commits before `done`, and
releases the session slot on every exit. Heartbeats are SSE comments.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable

from src.agent.adapters.llm_litellm import LlmUnavailable
from src.agent.adapters.structured_log import AdmitContext, log_request
from src.agent.app.http.utils.abort_cost import abort_usd
from src.agent.app.http.utils.sse import HEARTBEAT, frame, map_event, terminal
from src.agent.core.loop import Session
from src.agent.domain.stream import DraftDelta
from src.agent.domain.trace import Trace

_HEARTBEAT_S = 15.0


class Spend:
    """Admit snapshot. The route's bill hook replaces it after `charge`."""

    def __init__(self, admit: AdmitContext) -> None:
        self.admit = admit


def _pause() -> int:
    task = asyncio.current_task()
    if task is None:
        return 0
    absorbed = 0
    while task.cancelling():
        task.uncancel()
        absorbed += 1
    return absorbed


def _resume(absorbed: int) -> None:
    if not absorbed:
        return
    task = asyncio.current_task()
    if task is None:
        return
    for _ in range(absorbed):
        task.cancel()


async def _await(work: Callable[[], Awaitable[None]]) -> None:
    absorbed = _pause()
    try:
        await work()
    finally:
        _resume(absorbed)


def _fail(exc: BaseException) -> str:
    stop = "unavailable" if isinstance(exc, LlmUnavailable) else "error"
    return frame("error", {"stop": stop, "answer": None})


async def _keep(renew: Callable[[], Awaitable[bool]], lost: asyncio.Event, every: float) -> None:
    try:
        while True:
            await asyncio.sleep(every)
            if not await renew():
                lost.set()
                return
    except asyncio.CancelledError:
        return


async def _aclose(iterator: object) -> None:
    close = getattr(iterator, "aclose", None)
    if close is None:
        return
    absorbed = _pause()
    try:
        await close()
    except (asyncio.CancelledError, GeneratorExit, Exception):
        return
    finally:
        _resume(absorbed)


async def live_events(
    agent,
    question: str,
    session: Session | None,
    *,
    guardrails_ms: int,
    spend: Spend,
    cached_answer: str | None = None,
    persist: Callable[[Trace], Awaitable[bool]] | None = None,
    remember: Callable[[str], Awaitable[None]] | None = None,
    release: Callable[[], Awaitable[None]] | None = None,
    renew: Callable[[], Awaitable[bool]] | None = None,
    bill: Callable[[float], Awaitable[None]] | None = None,
    price_in: float = 0.0,
    price_out: float = 0.0,
    heartbeat_s: float = _HEARTBEAT_S,
    renew_s: float = 15.0,
    extra_context: str | None = None,
) -> AsyncIterator[str]:
    """Yield SSE frames for one run. One `done` or `error` ends a connected stream."""
    shown: list[str] = []
    billed = False
    lost = asyncio.Event()
    keeper: asyncio.Task[None] | None = None
    if renew is not None:
        keeper = asyncio.create_task(_keep(renew, lost, renew_s))

    async def charge_for(usd: float) -> None:
        nonlocal billed
        if billed or bill is None:
            return
        billed = True
        await bill(usd)

    slot_closed = False
    release_job: asyncio.Task[None] | None = None

    def arm_release() -> None:
        """Schedule slot release on a task the request cancel does not own.

        A later await on the cancelled request task can raise before `release`
        runs. This task still deletes the key. `slot_closed` makes the schedule
        once-only, including the success path.
        """
        nonlocal slot_closed, release_job
        if slot_closed:
            return
        slot_closed = True
        if keeper is None and release is None:
            return

        async def _go() -> None:
            if keeper is not None and not keeper.done():
                keeper.cancel()
                await asyncio.gather(keeper, return_exceptions=True)
            if release is not None:
                await release()

        release_job = asyncio.create_task(_go())

    try:
        if cached_answer is not None:
            saved = Trace(
                question=question,
                answer=cached_answer,
                stop="answer",
                unverified=False,
                guardrails_ms=guardrails_ms,
            )
            if persist is not None and not await persist(saved):
                yield frame("error", {"stop": "conflict", "answer": None})
                return
            yield terminal("answer", cached_answer, unverified=False, cached=True)
            return

        started = time.perf_counter()
        stream_kwargs = {"extra_context": extra_context} if extra_context else {}
        iterator = agent.astream(question, session, **stream_kwargs).__aiter__()
        pending: asyncio.Task[object] | None = asyncio.create_task(iterator.__anext__())
        lost_wait: asyncio.Task[bool] | None = asyncio.create_task(lost.wait())
        try:
            while True:
                assert pending is not None and lost_wait is not None
                finished, _pending_left = await asyncio.wait(
                    {pending, lost_wait},
                    timeout=heartbeat_s,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if not finished:
                    yield HEARTBEAT
                    continue
                if pending not in finished:
                    pending.cancel()
                    await asyncio.gather(pending, return_exceptions=True)
                    pending = None
                    await _aclose(iterator)
                    await charge_for(
                        abort_usd(question, "".join(shown), price_in=price_in, price_out=price_out)
                    )
                    yield frame("error", {"stop": "conflict", "answer": None})
                    return
                try:
                    event = pending.result()
                except StopAsyncIteration:
                    pending = None
                    break
                if isinstance(event, DraftDelta):
                    shown.append(event.text)
                pending = None
                yield map_event(event)
                pending = asyncio.create_task(iterator.__anext__())
        except (asyncio.CancelledError, GeneratorExit):
            arm_release()

            async def _stop_model() -> None:
                # One uncancel window. A later await is cancelled again.
                # Cancel the model before waiting on the slot task. That wait
                # must not skip the cancel.
                if pending is not None and not pending.done():
                    pending.cancel()
                    await asyncio.gather(pending, return_exceptions=True)
                await _aclose(iterator)
                if lost_wait is not None and not lost_wait.done():
                    lost_wait.cancel()
                    await asyncio.gather(lost_wait, return_exceptions=True)
                await charge_for(
                    abort_usd(question, "".join(shown), price_in=price_in, price_out=price_out)
                )
                if release_job is not None:
                    await asyncio.gather(release_job, return_exceptions=True)

            await _await(_stop_model)
            raise
        except Exception as exc:
            if pending is not None and not pending.done():
                pending.cancel()
            await _aclose(iterator)
            await charge_for(
                abort_usd(question, "".join(shown), price_in=price_in, price_out=price_out)
            )
            yield _fail(exc)
            return
        finally:

            async def _stop_waiters() -> None:
                if lost_wait is not None and not lost_wait.done():
                    lost_wait.cancel()
                if lost_wait is not None:
                    await asyncio.gather(lost_wait, return_exceptions=True)
                if pending is not None and not pending.done():
                    pending.cancel()
                    await asyncio.gather(pending, return_exceptions=True)

            try:
                await _await(_stop_waiters)
            except asyncio.CancelledError:
                pass

        await _aclose(iterator)
        trace = getattr(agent, "trace", None)
        if not isinstance(trace, Trace):
            await charge_for(
                abort_usd(question, "".join(shown), price_in=price_in, price_out=price_out)
            )
            yield frame("error", {"stop": "error", "answer": None})
            return
        trace.guardrails_ms = guardrails_ms
        await charge_for(trace.usd)
        log_request(
            trace,
            trace_id=uuid.uuid4().hex,
            e2e_ms=(time.perf_counter() - started) * 1000,
            admit=spend.admit,
        )
        if persist is not None and not await persist(trace):
            yield frame("error", {"stop": "conflict", "answer": None})
            return
        if remember is not None and trace.stop == "answer" and trace.answer and not trace.unverified:
            await remember(trace.answer)
        yield terminal(trace.stop, trace.answer, unverified=trace.unverified, cached=False)
    except (asyncio.CancelledError, GeneratorExit):
        arm_release()

        async def _abort() -> None:
            await charge_for(
                abort_usd(question, "".join(shown), price_in=price_in, price_out=price_out)
            )
            if release_job is not None:
                await asyncio.gather(release_job, return_exceptions=True)

        try:
            await _await(_abort)
        except asyncio.CancelledError:
            pass
        raise
    except Exception as exc:
        yield _fail(exc)
    finally:
        if not slot_closed:
            arm_release()
        if release_job is not None and not release_job.done():
            try:
                await asyncio.shield(release_job)
            except asyncio.CancelledError:
                raise
