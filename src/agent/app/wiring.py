"""Composition root. Public API: `build_agent`, `open_mcp`, `open_mcp_stdio`, `open_mcp_http`, `call_local_write`.

This is the only module that names the litellm client, the corpus adapter, the MCP
client, and the local tools together. Pass an already-started `mcp` for production
(`search_corpus` over MCP). `open_mcp` prefers `MCP_URL` (shared HTTP server) and
falls back to spawning stdio via `open_mcp_stdio`. Only `main.py`, the CLI, and
tests call these helpers — `build_agent` never starts a process or opens a URL.
The stub and opener paths are for tests (local corpus, no MCP). One executor and
one fault wrapper cover every tool. `run` answers one question and builds a new
executor so the tool deadline starts with that question. Each run reads `FAULTS`
and `FAULT_FIRST_N`, and retries a tool only when its spec is safe. The corpus
index is opened once for the session and reused for every search. `close`
releases a local index when the owner is finished; the caller that started MCP
closes the client. `reopen` replaces the index only when an outside caller asks.

`autonomy` defaults to `confirm`. Each run's executor receives one guard.
`read_only` omits side-effect tools from the specs the model sees. Those tools
stay on the executor, and the guard still refuses them. `confirm` pauses the
loop and leaves the pending call on this session. `resume` continues it.
`auto` runs the tool.
"""

import logging
import os
import shlex
import sys
import time
import uuid
from collections.abc import AsyncIterator, Callable, Mapping
from pathlib import Path

from src.agent.adapters.corpus_search import open_index
from src.agent.adapters.faults import FaultyTools, parse_faults
from src.agent.adapters.json_memory_store import JsonMemoryStore
from src.agent.adapters.jsonl_ledger import ListingsRequestJsonStore
from src.agent.adapters.mcp_client import McpTools
from src.agent.app.config import load_agent_config
from src.agent.core.critic import load_critic_messages
from src.agent.core.executor import Executor
from src.agent.core.guard import Guard
from src.agent.core.loop import AgentLoop, Session
from src.agent.core.memory import Memory
from src.agent.core.retry import RetryPolicy
from src.agent.core.search_defaults import bind_search_defaults
from src.agent.core.untrusted import wrap_untrusted
from src.agent.domain.ports import Clock, CorpusIndex, LlmPort, MemoryStorePort
from src.agent.domain.stream import StreamEvent
from src.agent.domain.trace import Trace
from src.agent.domain.types import Limits, PendingCall, ToolOutcome
from src.agent.tools.local_tools import LocalTools
from src.agent.tools.offer import SUBMIT_OFFER, OfferArgs, submit_offer
from src.agent.tools.registry import ToolSpec, build_specs, evidence_result_models, load_descriptions
from src.agent.tools.remember import REMEMBER, RememberArgs, run_remember
from src.agent.tools.search_corpus import SearchHit, search_corpus
from src.agent.tools.ticket import REQUEST_MORE_DETAILS, TicketArgs, request_more_details

ROOT = Path(__file__).resolve().parents[3]
_OFF = {"0", "false", "no", "off"}
log = logging.getLogger("agent.mcp")


def _ensure_agent_logging() -> None:
    """Make INFO logs visible in a terminal when the CLI has not configured logging."""
    if not logging.getLogger().handlers:
        logging.basicConfig(stream=sys.stderr, level=logging.INFO)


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
    """Local tools plus side-effect tools not already served by MCP.

    When the MCP server lists a write tool, that name is skipped here so the
    server owns the ledger and confirmation (P5.22–P5.23).
    """

    def __init__(
        self,
        inner: LocalTools,
        env: Mapping[str, str],
        session_id: Callable[[], str],
        *,
        skip: set[str] | None = None,
        memory: Memory | None = None,
    ) -> None:
        self._inner = inner
        self._env = env
        self._session_id = session_id
        self._skip = set(skip or ())
        self._memory = memory

    def specs(self) -> list[ToolSpec]:
        extra: list[ToolSpec] = []
        if self._memory is not None:
            extra.append(REMEMBER)
        if "request_more_details" not in self._skip:
            extra.append(REQUEST_MORE_DETAILS)
        if "submit_offer" not in self._skip:
            extra.append(SUBMIT_OFFER)
        return [*self._inner.specs(), *extra]

    def args_models(self) -> dict:
        models = self._inner.args_models()
        if self._memory is not None:
            models["remember"] = RememberArgs
        if "request_more_details" not in self._skip:
            models["request_more_details"] = TicketArgs
        if "submit_offer" not in self._skip:
            models["submit_offer"] = OfferArgs
        return models

    def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        if name == "remember" and self._memory is not None:
            return run_remember(self._memory.remember, args)
        if name == "request_more_details" and name not in self._skip:
            text = request_more_details(
                args["title"],
                args["body"],
                ledger=ListingsRequestJsonStore.from_env(self._env),
                session_id=self._session_id(),
            )
            return ToolOutcome(text=text, status="ok")
        if name == "submit_offer" and name not in self._skip:
            text = submit_offer(
                args["property"],
                args["price"],
                args["terms"],
                ledger=ListingsRequestJsonStore(
                    Path(self._env.get("AGENT_OFFERS_LEDGER", "output/offers.jsonl"))
                ),
                session_id=self._session_id(),
            )
            return ToolOutcome(text=text, status="ok")
        return self._inner.call(name, args, deadline)


def call_local_write(
    env: Mapping[str, str], session_id: str, name: str, args: Mapping, deadline: float
) -> ToolOutcome:
    """Run one write the MCP server does not list. Same ledger as the agent."""
    details = _DetailsRequest(
        LocalTools(None, calculate=False, metrics=False),
        env,
        lambda: session_id,
    )
    try:
        return details.call(name, dict(args), deadline)
    except Exception as exc:
        return ToolOutcome(text=f"ERROR: {exc}", status="error")


class _Routed:
    """One ToolPort for the executor: MCP tools go to the server, the rest stay local."""

    def __init__(self, local: _DetailsRequest, mcp: McpTools | None, mcp_specs: list[ToolSpec]) -> None:
        self._local = local
        self._mcp = mcp
        self._mcp_specs = mcp_specs

    def args_models(self) -> dict:
        return {**self._local.args_models(), **{spec.name: spec.args_model for spec in self._mcp_specs}}

    def call(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        if self._mcp is not None and name in {spec.name for spec in self._mcp_specs}:
            return self._mcp.call(name, args, deadline)
        return self._local.call(name, args, deadline)

    async def acall(self, name: str, args: dict, deadline: float) -> ToolOutcome:
        if self._mcp is not None and name in {spec.name for spec in self._mcp_specs}:
            return await self._mcp.acall(name, args, deadline)
        return self._local.call(name, args, deadline)


def _warm_mcp(client: McpTools) -> McpTools:
    try:
        client.start()
        names = [spec.name for spec in client.tool_specs()]
        log.info("agent.mcp: started, tools=%s", ",".join(names) or "(none)")
        log.info(
            "agent.mcp: warm-up search_corpus starting (cold embedder load may take minutes)"
        )
        began = time.monotonic()
        client.warm_up("search_corpus", {"query": "warm up", "k": 1})
        log.info("agent.mcp: warm-up done in %.1fs", time.monotonic() - began)
    except BaseException:
        client.close()
        raise
    return client


_MCP_ENV = (
    "CORPUS_INDEX_DIR",
    "ALLOWED_DOC_TYPES",
    "ENABLE_WRITE_TOOLS",
    "ROLE",
    "CORPUS_LEDGER",
    "CORPUS_AUDIT",
    "CONFIRM_MODE",
)


def open_mcp_stdio(
    env: Mapping[str, str] | None = None,
    clock: Clock | None = None,
    confirm: Callable[[str], bool] | None = None,
) -> McpTools:
    """Spawn the corpus server over stdio. Composition-root API for main and tests.

    The server gets only the vars it reads, not the full agent environment.
    Caller owns lifecycle: close the returned client when finished.
    """
    _ensure_agent_logging()
    source = os.environ if env is None else env
    command = [sys.executable, "-m", "src.corpus_mcp.server"]
    log.info("agent.mcp: starting stdio MCP (%s)", shlex.join(command))
    passed = {"PYTHONPATH": str(ROOT)}
    for name in _MCP_ENV:
        if source.get(name):
            passed[name] = source[name]
    client = McpTools(
        command,
        cwd=ROOT,
        env=passed,
        clock=clock or _MonotonicClock(),
        confirm=confirm,
    )
    return _warm_mcp(client)


def open_mcp_http(
    url: str,
    clock: Clock | None = None,
    confirm: Callable[[str], bool] | None = None,
) -> McpTools:
    """Connect to a shared streamable-HTTP corpus server. Does not spawn a process."""
    _ensure_agent_logging()
    log.info("agent.mcp: connecting to MCP_URL %s", url)
    client = McpTools(
        url=url,
        clock=clock or _MonotonicClock(),
        confirm=confirm,
    )
    return _warm_mcp(client)


def open_mcp(
    env: Mapping[str, str] | None = None,
    clock: Clock | None = None,
    confirm: Callable[[str], bool] | None = None,
) -> McpTools:
    """Prefer `MCP_URL` (shared HTTP); otherwise spawn stdio. Composition-root only."""
    _ensure_agent_logging()
    source = os.environ if env is None else env
    url = (source.get("MCP_URL") or "").strip()
    if url:
        return open_mcp_http(url, clock, confirm=confirm)
    return open_mcp_stdio(env, clock, confirm=confirm)


class AgentSession:
    """The object the CLI and the eval runner both call."""

    def __init__(
        self,
        start: Callable[[], AgentLoop],
        tool_names: set[str],
        owner: _CorpusOwner | None = None,
        memory: Memory | None = None,
        *,
        fixed_rag: Callable[[str], str] | None = None,
    ) -> None:
        self._start = start
        self.tool_names = tool_names
        self._owner = owner
        self.memory = memory
        self._fixed_rag = fixed_rag
        self._loop: AgentLoop | None = None
        self.pending: PendingCall | None = None
        self.trace: Trace | None = None

    def run(self, question: str, session: Session | None = None) -> Trace:
        """One user question. The tool deadline is this call's `max_seconds`."""
        extra: str | None = None
        if self._fixed_rag is not None:
            docs = self._fixed_rag(question)
            extra = f"Documents for the answer:\n{wrap_untrusted(docs)}"
        self._loop = self._start()
        return self._sync(self._loop.run(question, session=session, extra_context=extra))

    def resume(self, allowed: bool) -> Trace:
        """Continue a `confirm` pause. The pending call stays on this session until then."""
        if self._loop is None:
            raise RuntimeError("no run to resume")
        return self._sync(self._loop.resume(allowed))

    async def arun(self, question: str, session: Session | None = None) -> Trace:
        """Async `run`. `start` builds the executor; the loop awaits it."""
        extra: str | None = None
        if self._fixed_rag is not None:
            docs = self._fixed_rag(question)
            extra = f"Documents for the answer:\n{wrap_untrusted(docs)}"
        self._loop = self._start()
        return self._sync(await self._loop.arun(question, session=session, extra_context=extra))

    async def aresume(self, allowed: bool) -> Trace:
        """Async `resume`."""
        if self._loop is None:
            raise RuntimeError("no run to resume")
        return self._sync(await self._loop.aresume(allowed))

    async def astream(
        self,
        question: str,
        session: Session | None = None,
        extra_context: str | None = None,
    ) -> AsyncIterator[StreamEvent]:
        """Live progress for one question. The finished `Trace` is `trace`, not an event."""
        extra = (extra_context or "").strip()
        if self._fixed_rag is not None:
            docs = self._fixed_rag(question)
            rag = f"Documents for the answer:\n{wrap_untrusted(docs)}"
            extra = f"{extra}\n\n{rag}" if extra else rag
        extra = extra or None
        self._loop = self._start()
        self.trace = None
        self.pending = None
        try:
            async for event in self._loop.astream(question, session=session, extra_context=extra):
                yield event
        finally:
            if self._loop.trace is not None:
                self._sync(self._loop.trace)
            else:
                self.pending = self._loop.pending
                self.trace = None

    def export_checkpoint(self):
        """Loop pause snapshot. Raises when there is no run."""
        if self._loop is None:
            raise RuntimeError("no run to export")
        return self._loop.export_checkpoint()

    async def aresume_checkpoint(self, checkpoint, allowed: bool) -> Trace:
        """New loop from a stored pause, then async resume."""
        self._loop = self._start()
        self._loop.restore(checkpoint)
        return self._sync(await self._loop.aresume(allowed))

    def _sync(self, trace: Trace) -> Trace:
        self.pending = None if self._loop is None else self._loop.pending
        self.trace = trace
        return trace

    def close(self) -> None:
        """Release a local corpus index. Does not close MCP; the caller that started it does."""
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
    mcp: McpTools | None = None,
    clock: Clock | None = None,
    limits: Limits | None = None,
    prompt_version: str | None = None,
    calculate: bool | None = None,
    metrics: bool | None = None,
    environ: Mapping[str, str] | None = None,
    autonomy: str = "confirm",
    hold_writes: bool = False,
    memory: Memory | None = None,
    memory_store: MemoryStorePort | None = None,
    use_memory: bool = True,
    fixed_rag: bool = False,
    use_critic: bool = True,
    budget: int | None = 1500,
) -> AgentSession:
    """Wire one agent. Pass `llm` and `search`/`mcp` in tests so nothing is called for real.

    Production passes an already-started `mcp` from `open_mcp` (URL if `MCP_URL`
    is set, else stdio spawn). Without `mcp`, local search uses `search` or
    `opener` (tests); with neither, a local index is opened once and reused.
    With no prompt version and no `AGENT_PROMPT`, the newest complete pair under
    `prompts/agent/` is loaded.

    Ablation knobs (`use_memory`, `fixed_rag`, `use_critic`, `budget`) belong here
    in the composition root — not in core.
    """
    if llm is None and environ is None:
        _load_dotenv()
    env = os.environ if environ is None else environ
    version = prompt_version or env.get("AGENT_PROMPT", "").strip() or _latest_prompt()
    use_calculate = calculate if calculate is not None else _enabled(env.get("AGENT_CALCULATE"), True)
    use_metrics = True if metrics is None else metrics
    timer = clock or _MonotonicClock()
    owner: _CorpusOwner | None = None
    search_fn: Callable[[str, int], list[SearchHit]] | None = None
    if mcp is None:
        if search is None:
            owner = _CorpusOwner(opener or open_index)
            search_fn = owner.search
        else:
            search_fn = search
    local = LocalTools(search_fn, calculate=use_calculate, metrics=use_metrics)
    session = {"id": ""}
    mem: Memory | None = None
    if use_memory:
        mem = memory
        if mem is None and memory_store is not None:
            mem = Memory(memory_store)
        if mem is None:
            raw = env.get("AGENT_MEMORY_PATH", "").strip()
            store: MemoryStorePort = JsonMemoryStore(Path(raw)) if raw else _EphemeralMemoryStore()
            mem = Memory(store)
    if mcp is not None:
        # MCP tools/list has no usable result schema. Overlay evidence models from
        # local ToolSpecs that declare provides_evidence and are actually listed.
        _overlay_mcp_evidence(mcp, _known_local_specs())
    mcp_specs = mcp.tool_specs() if mcp is not None else []
    mcp_side_effects = {spec.name for spec in mcp_specs if spec.side_effect}
    details = _DetailsRequest(
        local, env, lambda: session["id"], skip=mcp_side_effects, memory=mem
    )
    tools = _Routed(details, mcp, mcp_specs)
    try:
        listed = [*mcp_specs, *details.specs()]
        visible = [spec for spec in listed if autonomy != "read_only" or not spec.side_effect]
        if fixed_rag:
            visible = [spec for spec in visible if spec.name != "search_corpus"]
        remote = {spec.name for spec in mcp_specs}
        local_visible = [spec for spec in visible if spec.name not in remote]
        shown = {spec.name for spec in visible}
        mcp_function_specs = [s for s in (mcp.function_specs() if mcp else []) if s["function"]["name"] in shown]
        specs = [*mcp_function_specs, *build_specs(local_visible, load_descriptions(version))]
        system = _system(version)
        critic_messages = load_critic_messages() if use_critic else None
        model = llm or _live_llm()
        prices = load_agent_config(env)
        confirmed = set(mcp_side_effects)
        if hold_writes:
            # The listing stream stores the card. Allow confirms on the server later.
            confirmed.discard("request_more_details")
            confirmed.discard("submit_offer")
        guard = Guard(
            autonomy,
            {spec.name for spec in listed if spec.side_effect},
            confirmed_by_server=confirmed,
        )
    except Exception:
        if owner is not None:
            owner.close()
        raise

    def start() -> AgentLoop:
        # Re-read AGENT_MAX_STEPS each run so task env works in one eval process.
        caps = _limits(env, limits)
        session["id"] = uuid.uuid4().hex
        executor = Executor(
            tools.args_models(),
            FaultyTools(tools, parse_faults(env), timer),
            timer,
            deadline=timer.now() + caps.max_seconds,
            max_call_seconds=caps.max_call_seconds,
            retry=RetryPolicy({spec.name: spec.safe for spec in listed}),
            guard=guard,
            untrusted={spec.name for spec in listed if spec.untrusted},
            evidence_models=evidence_result_models(listed),
        )
        return AgentLoop(
            model,
            executor,
            specs,
            system,
            timer,
            limits=caps,
            price_in=prices.price_in,
            price_out=prices.price_out,
            transports={name: "mcp" for name in remote},
            bind_arg_defaults=bind_search_defaults({"search_corpus"}),
            use_critic=use_critic,
            critic_messages=critic_messages,
            budget=budget,
        )

    fixed_docs: Callable[[str], str] | None = None
    if fixed_rag:
        fixed_docs = _fixed_rag_docs(search_fn, mcp)

    return AgentSession(
        start,
        {spec.name for spec in visible},
        owner=owner,
        memory=mem,
        fixed_rag=fixed_docs,
    )


def _fixed_rag_docs(
    search_fn: Callable[[str, int], list[SearchHit]] | None,
    mcp: McpTools | None,
) -> Callable[[str], str]:
    """One classic retrieval with the raw question; used when search is hidden."""

    def docs(question: str) -> str:
        if search_fn is not None:
            hits = search_fn(question, 4)
            if not hits:
                return "No hits."
            return "\n".join(
                f"[{hit.chunk_id}] {hit.section}: {hit.text}" for hit in hits
            )
        if mcp is not None:
            outcome = mcp.call("search_corpus", {"query": question, "k": 4}, deadline=time.monotonic() + 300)
            return outcome.text or "No hits."
        return "No hits."

    return docs


class _EphemeralMemoryStore:
    """Process-local store when `AGENT_MEMORY_PATH` is unset (tests and one-shot asks)."""

    def __init__(self) -> None:
        self._data: dict = {}

    def load(self) -> dict:
        return dict(self._data)

    def save(self, data: Mapping[str, object]) -> None:
        self._data = dict(data)

    async def aload(self) -> dict:
        return self.load()

    async def asave(self, data: Mapping[str, object]) -> None:
        self.save(data)


def _known_local_specs() -> list[ToolSpec]:
    """All agent-side ToolSpecs (contracts). Used to interpret MCP results by name."""
    return [
        *LocalTools(lambda _q, _k: [], calculate=True, metrics=True).specs(),
        REMEMBER,
        REQUEST_MORE_DETAILS,
        SUBMIT_OFFER,
    ]


def _overlay_mcp_evidence(mcp: McpTools, known: list[ToolSpec]) -> None:
    """Set evidence models from MCP list ∩ local specs that declare provides_evidence."""
    remote = {entry["function"]["name"] for entry in mcp.function_specs()}
    matched = [spec for spec in known if spec.name in remote]
    mcp.set_evidence_models(evidence_result_models(matched))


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


def _latest_prompt() -> str:
    """Highest vN that has both system.txt and tools-vN.json."""
    root = ROOT / "prompts" / "agent"
    numbers: list[int] = []
    for system in root.glob("v*/system.txt"):
        name = system.parent.name
        if not (name.startswith("v") and name[1:].isdigit()):
            continue
        number = int(name[1:])
        if (root / f"tools-v{number}.json").is_file():
            numbers.append(number)
    if not numbers:
        raise ValueError(f"no agent prompt in {root}")
    return f"v{max(numbers)}"


def _system(version: str) -> str:
    path = ROOT / "prompts" / "agent" / version / "system.txt"
    if not path.is_file():
        raise ValueError(f"system prompt not found: {path}")
    return path.read_text(encoding="utf-8").strip()


def _load_dotenv() -> None:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
