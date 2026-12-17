"""A listing thread offers submit_offer. A catalog session says where an offer is sent."""

import fakeredis
import pytest
from fastapi.testclient import TestClient

from src.agent.adapters.mcp_client import McpArgs, McpResult
from src.agent.app.api import create_app, get_llm
from src.agent.domain.types import LlmReply
from src.agent.tools.registry import ToolSpec
from tests.agent.investor_session import attach_investor

_WRITES = ("request_more_details", "submit_offer")


class _Server:
    """An MCP server that lists search, and the write tools when `writes` is set."""

    def __init__(self, writes: bool) -> None:
        self._names = ["search_corpus", *(_WRITES if writes else ())]

    def function_specs(self) -> list[dict]:
        return [
            {
                "type": "function",
                "function": {"name": name, "description": name, "parameters": {"type": "object"}},
            }
            for name in self._names
        ]

    def tool_specs(self) -> list[ToolSpec]:
        return [
            ToolSpec(
                name=name,
                args_model=McpArgs,
                tool_result=McpResult,
                safe=name == "search_corpus",
                side_effect=name in _WRITES,
                untrusted=True,
            )
            for name in self._names
        ]

    def set_evidence_models(self, models) -> None:
        return None

    def close(self) -> None:
        return None


class _Recorder:
    def __init__(self) -> None:
        self.tools: set[str] = set()
        self.system = ""

    async def astream(self, messages, specs):
        self.tools = {spec["function"]["name"] for spec in specs}
        self.system = messages[0].content
        yield "ok"
        yield LlmReply(content="ok", tokens_in=1, tokens_out=1)


def _ask(tmp_path, monkeypatch, *, listing: bool, writes: bool) -> _Recorder:
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr("src.agent.app.lifespan.connect", lambda url, factory=None: redis)
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "API_KEY_BUDGET_USD": "10",
            "SESSION_DB": str(tmp_path / "sessions.sqlite"),
            "USER_DB": str(tmp_path / "users.sqlite"),
            "AGENT_OFFERS_LEDGER": str(tmp_path / "offers.jsonl"),
            "TICKETS_PATH": str(tmp_path / "tickets.jsonl"),
        }
    )
    fake = _Recorder()
    app.dependency_overrides[get_llm] = lambda: fake
    with TestClient(app) as client:
        attach_investor(app, client)
        app.state.mcp = _Server(writes)
        path = "/listings/lst-1/thread" if listing else "/ask/thread"
        session_id = client.post(path).json()["session_id"]
        reply = client.post(f"/sessions/{session_id}/ask", json={"question": "Send my offer."})
        assert reply.status_code == 200
    return fake


@pytest.mark.parametrize("writes", [False, True])
def test_listing_thread_lists_submit_offer_whether_or_not_the_server_does(
    tmp_path, monkeypatch, writes
):
    seen = _ask(tmp_path, monkeypatch, listing=True, writes=writes)
    assert set(_WRITES) <= seen.tools
    assert "catalog conversation" not in seen.system


@pytest.mark.parametrize("writes", [False, True])
def test_catalog_session_sends_the_user_to_the_listing_thread(tmp_path, monkeypatch, writes):
    seen = _ask(tmp_path, monkeypatch, listing=False, writes=writes)
    assert not set(_WRITES) & seen.tools
    text = seen.system.lower()
    assert "listing" in text and "thread" in text and "submit_offer" in text
    for denial in ("does not exist", "do not exist", "no offer tool", "cannot send offers"):
        assert denial not in text
