"""P6.27: ablation flags change wiring in app/runner only."""

import json

from src.agent.app.wiring import build_agent
from src.agent.domain.types import LlmReply, Message
from src.agent.tools.search_corpus import SearchHit
from src.agent_eval.run import ablation_kwargs
from tests.agent.test_wiring import _Clock


class _CaptureLlm:
    def __init__(self) -> None:
        self.messages: list[list[Message]] = []
        self.specs: list = []

    def chat(self, messages, specs):
        self.messages.append(list(messages))
        self.specs = list(specs)
        return LlmReply(content="done", tool_calls=[], tokens_in=1, tokens_out=1)


def _hit() -> SearchHit:
    return SearchHit(
        chunk_id="html__doc#0",
        source="doc.html",
        section="S",
        as_of="2024-01-01",
        text="The asking price is 1189900.",
    )


def test_ablation_kwargs_maps_cli_flags():
    assert ablation_kwargs(no_memory=True, fixed_rag=True, no_critic=True, budget=0) == {
        "use_memory": False,
        "fixed_rag": True,
        "use_critic": False,
        "budget": None,
    }
    assert ablation_kwargs() == {
        "use_memory": True,
        "fixed_rag": False,
        "use_critic": True,
        "budget": 1500,
    }


def test_no_memory_clears_agent_memory():
    llm = _CaptureLlm()
    agent = build_agent(
        llm=llm,
        search=lambda q, k: [],
        clock=_Clock(),
        prompt_version="v1",
        use_memory=False,
    )
    assert agent.memory is None


def test_no_critic_disables_loop_critic(monkeypatch):
    from src.agent.core import loop as loop_mod

    seen: list[bool] = []
    real_init = loop_mod.AgentLoop.__init__

    def spy(self, *args, **kwargs):
        seen.append(bool(kwargs.get("use_critic", True)))
        return real_init(self, *args, **kwargs)

    monkeypatch.setattr(loop_mod.AgentLoop, "__init__", spy)
    build_agent(
        llm=_CaptureLlm(),
        search=lambda q, k: [],
        clock=_Clock(),
        prompt_version="v1",
        use_critic=False,
    ).run("hi")
    assert seen == [False]


def test_budget_zero_passes_none_to_loop(monkeypatch):
    from src.agent.core import loop as loop_mod

    seen: list = []
    real_init = loop_mod.AgentLoop.__init__

    def spy(self, *args, **kwargs):
        seen.append(kwargs.get("budget", "missing"))
        return real_init(self, *args, **kwargs)

    monkeypatch.setattr(loop_mod.AgentLoop, "__init__", spy)
    build_agent(
        llm=_CaptureLlm(),
        search=lambda q, k: [],
        clock=_Clock(),
        prompt_version="v1",
        budget=None,
    ).run("hi")
    assert seen == [None]


def test_fixed_rag_hides_search_and_injects_docs():
    from src.agent.core.loop import Session
    from src.agent.core.untrusted import CLOSE, OPEN

    llm = _CaptureLlm()
    searches: list[str] = []

    def search(query: str, k: int):
        searches.append(query)
        return [_hit()]

    agent = build_agent(
        llm=llm,
        search=search,
        clock=_Clock(),
        prompt_version="v1",
        fixed_rag=True,
    )
    assert "search_corpus" not in agent.tool_names
    question = "What is the asking price?"
    session = Session()
    trace = agent.run(question, session=session)
    assert searches == [question]
    assert "search_corpus" not in {spec["function"]["name"] for spec in llm.specs}
    assert trace.question == question
    user = next(m.content for m in llm.messages[0] if m.role == "user")
    assert user == question
    assert "1189900" not in user
    prompt = "\n".join(m.content for m in llm.messages[0])
    assert OPEN in prompt and CLOSE in prompt
    assert "1189900" in prompt
    assert "html__doc#0" in prompt or "Documents" in prompt
    assert [m.content for m in session.history if m.role == "user"] == [question]
