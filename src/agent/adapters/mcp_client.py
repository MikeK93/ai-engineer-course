"""MCP client edge. Public API: `McpTools`.

`McpTools` is a `ToolPort` over one MCP server. Two transports:

- stdio: `command` + `cwd` + `env` spawn a subprocess (unit tests, optional local use).
- HTTP: `url` connects to a shared streamable-HTTP server (Cursor / `main.py agent`).

`start` shakes hands and reads `tools/list`; the tool specs the model sees come from that
list, never from this repo. `call` never raises: a server error, a timeout, a dead
connection, or an odd reply is an `ERROR:` outcome. `start` and `warm_up` raise
`McpStartError` with the command or URL and, for stdio, the tail of the server's stderr,
because a server that cannot start should stop the run, not hide in a trace.

Sync over async: `ToolPort.call` is sync and the `mcp` client is async. One daemon thread
runs one event loop for the life of the client. A single task on that loop owns the
connection (anyio needs one task to enter and leave it); callers hand work to the loop
with `run_coroutine_threadsafe` and wait with a timeout.

For stdio, the server gets the library's small allow-list of environment variables
(PATH, SYSTEMROOT, ...) plus only the `env` passed in. The agent's other variables,
such as API keys, do not reach it.
"""

import asyncio
import concurrent.futures
import inspect
import shlex
import tempfile
import threading
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from mcp import Client, types
from mcp.client.stdio import StdioServerParameters, stdio_client
from pydantic import BaseModel, ConfigDict, RootModel

from src.agent.domain.ports import Clock
from src.agent.domain.types import ToolOutcome
from src.agent.tools.registry import ToolSpec


class McpStartError(RuntimeError):
    """The server did not start or failed its warm-up. The text names the command/URL and stderr."""


class McpArgs(BaseModel):
    """Arguments for a server tool. The server owns the schema and checks it; any field passes here."""

    model_config = ConfigDict(extra="allow")


class McpResult(RootModel[Any]):
    """A server tool's reply is not checked by the agent."""


class McpTools:
    """A `ToolPort` backed by one MCP server (stdio subprocess or HTTP URL)."""

    def __init__(
        self,
        command: Sequence[str] | None = None,
        *,
        cwd: Path | None = None,
        env: Mapping[str, str] | None = None,
        clock: Clock,
        url: str | None = None,
        confirm: Callable[[str], bool | Awaitable[bool]] | None = None,
        evidence_models: Mapping[str, type[BaseModel]] | None = None,
    ) -> None:
        if (url is None) == (command is None):
            raise ValueError("pass exactly one of command or url")
        self._url = url
        self._params: StdioServerParameters | None = None
        self._errlog = None
        if command is not None:
            if cwd is None or env is None:
                raise ValueError("stdio mode requires cwd and env")
            self._params = StdioServerParameters(
                command=command[0], args=list(command[1:]), env=dict(env), cwd=cwd
            )
            self._errlog = tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace")
        self._clock = clock
        self._confirm = confirm
        # MCP tools/list has no usable result model (output_schema is always `{result: str}`).
        # Composition root overlays agent-side evidence models for tools that provide citations.
        self._evidence_models = dict(evidence_models or {})
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._client: Client | None = None
        self._tools: list[Any] = []
        self._stop: asyncio.Event | None = None
        self._main: concurrent.futures.Future | None = None

    def set_confirm(self, confirm: Callable[[str], bool | Awaitable[bool]] | None) -> None:
        """Replace the elicitation answer function (CLI / eval task.confirm)."""
        self._confirm = confirm

    def set_evidence_models(self, models: Mapping[str, type[BaseModel]]) -> None:
        """Overlay agent-side result models for listed tools that provide citation evidence.

        MCP tools/list has no usable result schema. Composition root matches listed
        names against local ToolSpecs and passes the intersection here.
        """
        self._evidence_models = dict(models)

    def start(self, timeout: float = 60.0) -> None:
        """Connect and read the tool list. Raises `McpStartError` if it cannot."""
        self._thread.start()
        ready: concurrent.futures.Future = concurrent.futures.Future()
        self._main = asyncio.run_coroutine_threadsafe(self._run(ready), self._loop)
        try:
            ready.result(timeout)
        except concurrent.futures.TimeoutError:
            reason = f"timed out after {timeout:.0f} s"
        except BaseException as exc:
            # Include message (and ExceptionGroup children) — type name alone hid "Connection closed".
            reason = _format_exception_brief(exc)
        else:
            return
        raise McpStartError(self._start_failure(reason))

    def warm_up(self, name: str, args: dict[str, Any], timeout: float = 300.0) -> None:
        """One real call so the first question does not pay for it.

        Default timeout is generous: the first search_corpus may load the embedder
        (SentenceTransformer / HF) inside the server process. Raises `McpStartError`
        on an error.
        """
        outcome = self.call(name, args, self._clock.now() + timeout)
        if outcome.status != "ok":
            raise McpStartError(self._start_failure(f"warm-up call {name} failed: {outcome.text}"))

    def _start_failure(self, reason: str) -> str:
        if self._url is not None:
            return f"MCP server failed to start ({reason}).\nurl: {self._url}"
        assert self._params is not None and self._errlog is not None
        command = shlex.join([self._params.command, *self._params.args])
        self._errlog.flush()
        self._errlog.seek(0)
        tail = "\n".join(self._errlog.read().splitlines()[-15:]) or "(no output)"
        return f"MCP server failed to start ({reason}).\ncommand: {command}\nstderr tail:\n{tail}"

    async def _run(self, ready: concurrent.futures.Future) -> None:
        try:
            if self._url is not None:
                transport: Any = self._url
            else:
                assert self._params is not None and self._errlog is not None
                transport = stdio_client(self._params, errlog=self._errlog)
            # legacy: stdio/HTTP need an elicitation back-channel for write confirms.
            # auto mode raises NoBackChannelError on ctx.elicit (see P5.13 spike).
            async with Client(
                transport,
                mode="legacy",
                elicitation_callback=self._elicit,
            ) as client:
                self._client = client
                self._tools = list((await client.list_tools()).tools)
                self._stop = asyncio.Event()
                ready.set_result(None)
                await self._stop.wait()
        except BaseException as exc:
            if not ready.done():
                ready.set_exception(exc)
            self._client = None

    def function_specs(self) -> list[dict[str, Any]]:
        """OpenAI function specs, straight from the server's `tools/list`."""
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description or "",
                    "parameters": tool.input_schema,
                },
            }
            for tool in self._tools
        ]

    def tool_specs(self) -> list[ToolSpec]:
        """Executor specs. A tool is `safe` (retried) when the server marks it read-only."""
        specs = []
        for tool in self._tools:
            read_only = bool(tool.annotations and tool.annotations.read_only_hint)
            tool_result = self._evidence_models.get(tool.name, McpResult)
            specs.append(
                ToolSpec(
                    name=tool.name,
                    args_model=McpArgs,
                    tool_result=tool_result,
                    safe=read_only,
                    side_effect=not read_only,
                    # Server text is outside the model (corpus hits and write replies).
                    untrusted=True,
                    provides_evidence=tool_result is not McpResult,
                )
            )
        return specs

    async def _elicit(self, _context: Any, params: types.ElicitRequestParams) -> types.ElicitResult | types.ErrorData:
        """Answer server confirmation. Without `confirm`, elicitation is unsupported."""
        if self._confirm is None:
            return types.ErrorData(code=types.INVALID_REQUEST, message="Elicitation not supported")
        message = getattr(params, "message", "") or ""
        decision = self._confirm(message)
        if inspect.isawaitable(decision):
            decision = await decision
        if decision:
            return types.ElicitResult(action="accept", content={"confirm": True})
        return types.ElicitResult(action="decline")

    def call(self, name: str, args: dict[str, Any], deadline: float) -> ToolOutcome:
        """Run one tool on the server. `deadline` is absolute (`Clock.now`)."""
        remaining = deadline - self._clock.now()
        if remaining <= 0:
            return _error("deadline passed before the call")
        client = self._client
        if client is None:
            return _error("MCP server is not running")
        future = asyncio.run_coroutine_threadsafe(
            client.call_tool(name, args, read_timeout_seconds=remaining), self._loop
        )
        try:
            result = future.result(remaining + 1.0)
        except concurrent.futures.TimeoutError:
            future.cancel()
            return _error(f"{name} timed out after {remaining:.0f} s")
        except Exception as exc:
            return _error(_format_mcp_exception(exc))
        return _tool_outcome(name, result)

    async def acall(self, name: str, args: dict[str, Any], deadline: float) -> ToolOutcome:
        """Async `call`. Awaits the MCP-thread future. Does not call `Future.result`."""
        remaining = deadline - self._clock.now()
        if remaining <= 0:
            return _error("deadline passed before the call")
        client = self._client
        if client is None:
            return _error("MCP server is not running")
        future = asyncio.run_coroutine_threadsafe(
            client.call_tool(name, args, read_timeout_seconds=remaining), self._loop
        )
        try:
            result = await asyncio.wait_for(asyncio.wrap_future(future), remaining + 1.0)
        except TimeoutError:
            future.cancel()
            return _error(f"{name} timed out after {remaining:.0f} s")
        except Exception as exc:
            return _error(_format_mcp_exception(exc))
        return _tool_outcome(name, result)

    def close(self) -> None:
        """Stop the connection and the loop thread. Safe to call twice or after a failed start."""
        if self._stop is not None:
            self._loop.call_soon_threadsafe(self._stop.set)
        if self._main is not None and self._stop is None:
            self._main.cancel()
        if self._main is not None:
            try:
                self._main.result(10)
            except Exception:
                pass
        if self._thread.is_alive():
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(5)
        self._client = None
        if self._errlog is not None:
            self._errlog.close()


def _tool_outcome(name: str, result: Any) -> ToolOutcome:
    text = "".join(block.text for block in result.content if getattr(block, "type", "") == "text")
    if result.is_error:
        # The mcp library prefixes ToolError with "Error executing tool {name}: ".
        prefix = f"Error executing tool {name}: "
        if text.startswith(prefix):
            text = text[len(prefix) :]
        return _error(text or "tool failed")
    # Pure MCP tools return the same ERROR: text as LocalTools (no ToolError wrap).
    if text.startswith("ERROR:"):
        return ToolOutcome(text=text, status="error")
    return ToolOutcome(text=text, status="ok")


def _error(message: str) -> ToolOutcome:
    return ToolOutcome(text=f"ERROR: {message}", status="error")


def _format_exception_brief(exc: BaseException) -> str:
    """Type, optional MCP code, message, and nested cause — no 'MCP call failed' wrapper."""
    name = type(exc).__name__
    code = getattr(exc, "code", None)
    message = str(exc).strip()
    if isinstance(exc, BaseExceptionGroup):
        # First line only; the full group dump is huge and stderr usually has the root cause.
        message = message.splitlines()[0] if message else ""
        children = ", ".join(_format_exception_brief(child) for child in exc.exceptions[:3])
        if children:
            message = f"{message}; {children}" if message else children
    if code is not None and message:
        head = f"{name}({code}: {message})"
    elif message:
        head = f"{name}: {message}"
    else:
        head = name
    cause = exc.__cause__ or exc.__context__
    if cause is not None and cause is not exc:
        nested = str(cause).strip() or type(cause).__name__
        if nested != type(cause).__name__:
            head = f"{head}; cause: {type(cause).__name__}: {nested}"
        else:
            head = f"{head}; cause: {nested}"
    return head


def _format_mcp_exception(exc: BaseException) -> str:
    """Surface type, code, message, and nested cause so warm-up / call failures are diagnosable."""
    return f"MCP call failed ({_format_exception_brief(exc)})"
