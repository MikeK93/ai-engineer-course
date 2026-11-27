"""Composition root. Public API: `build_agent`.

This is the only module that names the litellm client, the corpus adapter, and
the local tools together. `run` answers one question and builds a new executor
so the tool deadline starts with that question. The corpus index is opened once
for the session and reused for every search. `close` releases it when the owner
is finished. `reopen` replaces it only when an outside caller asks.
"""

import os
import time
from collections.abc import Callable, Mapping
from pathlib import Path

from src.agent.adapters.corpus_search import SearchHit, open_index
from src.agent.adapters.local_tools import LocalTools
from src.agent.app.config import load_agent_config
from src.agent.core.executor import Executor
from src.agent.core.loop import AgentLoop
from src.agent.domain.ports import Clock, CorpusIndex, LlmPort
from src.agent.domain.trace import Trace
from src.agent.domain.types import Limits
from src.agent.tools.registry import build_specs, load_descriptions

ROOT = Path(__file__).resolve().parents[3]
_OFF = {"0", "false", "no", "off"}


class _MonotonicClock:
    def now(self) -> float:
        return time.monotonic()


class AgentSession:
    """The object the CLI and the eval runner both call."""

    def __init__(self, run: Callable[[str], Trace], tool_names: set[str], tools: LocalTools) -> None:
        self._run = run
        self.tool_names = tool_names
        self._tools = tools

    def run(self, question: str) -> Trace:
        """One user question. The tool deadline is this call's `max_seconds`."""
        return self._run(question)

    def close(self) -> None:
        """Release the corpus index. Searches do not call this."""
        self._tools.close()

    def reopen(self) -> None:
        """Close the index and open another. Only an outside caller asks for this."""
        self._tools.reopen()


def build_agent(
    *,
    llm: LlmPort | None = None,
    search: Callable[[str, int], list[SearchHit]] | None = None,
    opener: Callable[[], CorpusIndex] | None = None,
    clock: Clock | None = None,
    limits: Limits | None = None,
    prompt_version: str | None = None,
    calculate: bool | None = None,
    metrics: bool | None = None,
    environ: Mapping[str, str] | None = None,
) -> AgentSession:
    """Wire one agent. Pass `llm` and `search` in tests so nothing is called for real.

    With no `search` stub, the corpus index is opened once here and reused for
    every question this session runs.
    """
    if llm is None and environ is None:
        _load_dotenv()
    env = os.environ if environ is None else environ
    version = prompt_version or env.get("AGENT_PROMPT", "").strip() or "v1"
    use_calculate = calculate if calculate is not None else _enabled(env.get("AGENT_CALCULATE"), True)
    use_metrics = True if metrics is None else metrics
    caps = _limits(env, limits)
    timer = clock or _MonotonicClock()
    tools = _tools(search, opener, calculate=use_calculate, metrics=use_metrics)
    try:
        specs = build_specs(tools.specs(), load_descriptions(version))
        system = _system(version)
        model = llm or _live_llm()
        prices = load_agent_config(env)
    except Exception:
        tools.close()
        raise

    def run(question: str) -> Trace:
        executor = Executor(
            tools.args_models(),
            tools,
            timer,
            deadline=timer.now() + caps.max_seconds,
        )
        loop = AgentLoop(
            model,
            executor,
            specs,
            system,
            timer,
            limits=caps,
            price_in=prices.price_in,
            price_out=prices.price_out,
        )
        return loop.run(question)

    return AgentSession(run, {spec.name for spec in tools.specs()}, tools)


def _tools(
    search: Callable[[str, int], list[SearchHit]] | None,
    opener: Callable[[], CorpusIndex] | None,
    *,
    calculate: bool,
    metrics: bool,
) -> LocalTools:
    """Open the index once when this session is the owner. A search stub skips that."""
    if search is not None:
        return LocalTools(search, calculate=calculate, metrics=metrics)
    open_fn = opener or open_index
    return LocalTools(index=open_fn(), opener=open_fn, calculate=calculate, metrics=metrics)


def _live_llm() -> LlmPort:
    from src.agent.adapters.llm_litellm import LiteLlm

    cfg = load_agent_config()
    return LiteLlm(model=cfg.model, api_key=cfg.api_key)


def _limits(env: Mapping[str, str], limits: Limits | None) -> Limits:
    if limits is not None:
        return limits
    raw = env.get("AGENT_MAX_STEPS", "").strip()
    if not raw:
        return Limits()
    return Limits(max_steps=int(raw))


def _enabled(raw: str | None, default: bool) -> bool:
    if raw is None or not str(raw).strip():
        return default
    return str(raw).strip().lower() not in _OFF


def _system(version: str) -> str:
    path = ROOT / "prompts" / "agent" / version / "system.txt"
    if not path.is_file():
        raise ValueError(f"system prompt not found: {path}")
    return path.read_text(encoding="utf-8").strip()


def _load_dotenv() -> None:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
