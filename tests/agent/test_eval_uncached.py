"""Eval stays off the response cache. The live baseline is the P2.G gate."""

import inspect

import src.agent.adapters.response_cache as cache
import src.agent_eval.run as runner
from src.agent.domain.trace import Trace


class _Task:
    id = "t1"
    kind = "lookup"
    question = "What is the price?"

    def model_dump(self) -> dict:
        return {"id": self.id, "kind": self.kind, "question": self.question, "must": []}


def test_eval_runner_never_calls_the_response_cache(monkeypatch):
    source = inspect.getsource(runner)
    assert "response_cache" not in source
    assert "semantic_cache" not in source
    assert "cache_key" not in source

    def boom(*_args, **_kwargs):
        raise AssertionError("eval called the response cache")

    monkeypatch.setattr(cache, "fetch", boom)
    monkeypatch.setattr(cache, "store", boom)

    def run_question(question: str, **_kwargs) -> Trace:
        return Trace(question=question, answer="2", stop="answer")

    runner.run_tasks(
        run_question,
        [_Task()],
        repeat=1,
        write=lambda *_args: None,
        available=set(),
        environ={},
    )
