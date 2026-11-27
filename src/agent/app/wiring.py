"""Composition root. Public API: `build_agent`.

This is the only module that names the litellm client, the corpus adapter, and
the local tools together. `run` answers one question and builds a new executor
so the tool deadline starts with that question. Each run reads `FAULTS` and
`FAULT_FIRST_N`, and retries a tool only when its spec is safe. The corpus
index is opened once for the session and reused for every search. `close`
releases it when the owner is finished. `reopen` replaces it only when an
outside caller asks.

`autonomy` defaults to `confirm`. Each run's executor receives one guard.
`read_only` omits side-effect tools from the specs the model sees. Those tools
stay on the executor, and the guard still refuses them. With no confirm
callable, a side effect is declined. `set_confirm` replaces that callable
for the next question.
"""

import os
import time
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path

from src.agent.adapters.corpus_search import open_index
from src.agent.adapters.faults import FaultyTools, parse_faults
from src.agent.adapters.jsonl_ledger import ListingsRequestJsonStore
from src.agent.app.config import load_agent_config
from src.agent.core.executor import Executor
from src.agent.core.guard import Confirm, Guard
from src.agent.core.loop import AgentLoop
from src.agent.core.retry import RetryPolicy
from src.agent.domain.ports import Clock, CorpusIndex, LlmPort
from src.agent.domain.trace import Trace
from src.agent.domain.types import Limits, ToolOutcome
from src.agent.tools.local_tools import LocalTools
from src.agent.tools.registry import ToolSpec, build_specs, load_descriptions
from src.agent.tools.search_corpus import SearchHit, search_corpus
from src.agent.tools.ticket import REQUEST_MORE_DETAILS, TicketArgs, request_more_details

ROOT = Path(__file__).resolve().parents[3]
_OFF = {"0", "false", "no", "off"}


class _MonotonicClock:
    def now(self) -> float:
        return time.monotonic()


class _CorpusOwner:
    """One open index for the session. Search errors do not close or reopen it."""

    def __init__(self, opener: Callable[[], CorpusIndex]) -> None:
        self._opener = opener
        self._index = opener()
        self._closed = False

    def search(self, query: str, k: int) -> list[SearchHit]:
        if self._index is None:
            raise RuntimeError("corpus index is not open")
        return search_corpus(self._index, query, k=k)

    def close(self) -> None:
        if self._index is None or self._closed:
            return
        self._index.close()
        self._closed = True

    def reopen(self) -> None:
        self.close()
        self._index = self._opener()
        self._closed = False


class _DetailsRequest:
    """Local tools plus one details request. The ledger file opens on that call."""

    def __init__(self, inner: LocalTools, env: Mapping[str, str], session_id: Callable[[], str]) -> None:
        self._inner = inner
        self._env = env
        self._session_id = session_id

    def specs(self) -> list[ToolSpec]:
        return [*self._inner.specs(), REQUEST_MORE_DETAILS]

    def args_models(self) -> dict:
        models = self._inner.args_models()
        models["request_more_details"] = TicketArgs
        return models

    def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        if name != "request_more_details":
            return self._inner.call(name, args, deadline)
        text = request_more_details(
            args["title"],
            args["body"],
            ledger=ListingsRequestJsonStore.from_env(self._env),
            session_id=self._session_id(),
        )
        return ToolOutcome(text=text, status="ok")


class _ConfirmChoice:
    """The guard calls this object. `set_confirm` replaces `fn` for the next question."""

    def __init__(self, fn: Confirm) -> None:
        self.fn = fn

    def __call__(self, name: str, args: Mapping[str, object]) -> bool:
        return self.fn(name, args)


class AgentSession:
    """The object the CLI and the eval runner both call."""

    def __init__(
        self,
        run: Callable[[str], Trace],
        tool_names: set[str],
        owner: _CorpusOwner | None = None,
        confirm: _ConfirmChoice | None = None,
    ) -> None:
        self._run = run
        self.tool_names = tool_names
        self._owner = owner
        self._confirm = confirm

    def set_confirm(self, confirm: Confirm) -> None:
        """Use `confirm` the next time the guard asks. The model does not supply it."""
        if self._confirm is None:
            raise RuntimeError("this session has no confirm hook")
        self._confirm.fn = confirm

    def run(self, question: str) -> Trace:
        """One user question. The tool deadline is this call's `max_seconds`."""
        return self._run(question)

    def close(self) -> None:
        """Release the corpus index. Searches do not call this."""
        if self._owner is not None:
            self._owner.close()

    def reopen(self) -> None:
        """Close the index and open another. Only an outside caller asks for this."""
        if self._owner is None:
            raise RuntimeError("no index to reopen")
        self._owner.reopen()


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
    autonomy: str = "confirm",
    confirm: Confirm | None = None,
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
    owner: _CorpusOwner | None = None
    if search is None:
        owner = _CorpusOwner(opener or open_index)
        search_fn: Callable[[str, int], list[SearchHit]] = owner.search
    else:
        search_fn = search
    local = LocalTools(search_fn, calculate=use_calculate, metrics=use_metrics)
    session = {"id": ""}
    tools = _DetailsRequest(local, env, lambda: session["id"])
    try:
        listed = tools.specs()
        visible = [spec for spec in listed if autonomy != "read_only" or not spec.side_effect]
        specs = build_specs(visible, load_descriptions(version))
        system = _system(version)
        model = llm or _live_llm()
        prices = load_agent_config(env)
        choice = _ConfirmChoice(confirm if confirm is not None else (lambda name, args: False))
        guard = Guard(
            autonomy,
            choice,
            {spec.name for spec in listed if spec.side_effect},
        )
    except Exception:
        if owner is not None:
            owner.close()
        raise

    def run(question: str) -> Trace:
        session["id"] = uuid.uuid4().hex
        executor = Executor(
            tools.args_models(),
            FaultyTools(tools, parse_faults(env), timer),
            timer,
            deadline=timer.now() + caps.max_seconds,
            retry=RetryPolicy({spec.name: spec.safe for spec in listed}),
            guard=guard,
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

    return AgentSession(run, {spec.name for spec in visible}, owner=owner, confirm=choice)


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
