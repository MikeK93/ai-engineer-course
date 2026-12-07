"""App lifespan. Health is up, and a dependency override supplies the LLM."""

from fastapi import Depends
from fastapi.testclient import TestClient

from src.agent.app.api import create_app, get_llm


class FakeLLM:
    async def achat(self, messages, specs):
        raise AssertionError("achat should not run")


class FakeMcp:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


def test_health_and_llm_override(monkeypatch):
    opened: list[str] = []
    mcp = FakeMcp()

    def open_http(url, clock=None, confirm=None):
        opened.append(url)
        return mcp

    def stdio(*_args, **_kwargs):
        raise AssertionError("stdio MCP")

    monkeypatch.setattr("src.agent.app.lifespan.open_mcp_http", open_http)
    monkeypatch.setattr("src.agent.app.wiring.open_mcp_stdio", stdio)
    monkeypatch.setattr(
        "src.agent.app.lifespan.connect",
        lambda url, factory=None: {"url": url},
    )
    app = create_app(
        environ={
            "REDIS_URL": "redis://example/0",
            "MCP_URL": "http://mcp.test/mcp",
        }
    )
    app.dependency_overrides[get_llm] = lambda: FakeLLM()

    @app.get("/llm-name")
    def llm_name(llm=Depends(get_llm)) -> dict[str, str]:
        return {"name": type(llm).__name__}

    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok"}
        assert client.get("/health").status_code == 200
        assert client.get("/llm-name").json() == {"name": "FakeLLM"}
        assert type(app.state.llm).__name__ == "LiteLlm"
        assert hasattr(app.state.llm, "achat")
    assert opened == ["http://mcp.test/mcp"]
    assert mcp.closed is True
