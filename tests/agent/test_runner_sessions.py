"""P6.23: multi-session runner; feedback items are not injected as user text."""

from src.agent.core.feedback import record_feedback
from src.agent.core.loop import Session
from src.agent.core.memory import Memory
from src.agent.domain.trace import Trace
from src.agent.domain.types import Message
from src.agent_eval.run import run_tasks
from src.agent_eval.task_schema import Task
from tests.agent.test_memory import InMemoryStore


class _FakeAgent:
    """Records every run call. Echoes feedback rules into the answer when present."""

    def __init__(self, memory: Memory) -> None:
        self.memory = memory
        self.calls: list[tuple[str, list[str]]] = []
        self.user_messages: list[str] = []

    def run(self, question: str, session: Session | None = None) -> Trace:
        history_users = []
        if session is not None:
            history_users = [m.content for m in session.history if m.role == "user"]
            session.history.append(Message(role="user", content=question))
            session.history.append(Message(role="assistant", content="ok"))
        self.user_messages.append(question)
        rules = list(self.memory.feedback_rules()) if self.memory else []
        self.calls.append((question, rules))
        answer = "ok"
        if rules:
            answer = f"ok; style={rules[-1]}"
        return Trace(question=question, answer=answer, stop="answer")


def _session_task() -> Task:
    return Task.model_validate(
        {
            "id": "feedback_demo",
            "kind": "feedback",
            "question": "",
            "must": [],
            "tools": [],
            "relevant": [],
            "why": "feedback between sessions",
            "sessions": [
                [
                    {"user": "How do I care for the chain?"},
                    {"feedback": "down", "comment": "answer in 3 bullets"},
                ],
                [
                    {
                        "user": "How do I store the battery?",
                        "check": {"must": [["ok"]]},
                    }
                ],
            ],
        }
    )


def test_sessions_apply_feedback_without_injecting_user_text(tmp_path):
    memory = Memory(InMemoryStore())
    agent = _FakeAgent(memory)
    seen: list[Trace] = []

    code = run_tasks(
        agent.run,
        [_session_task()],
        repeat=1,
        write=lambda task_id, repeat, trace: seen.append(trace),
        available=set(),
        memory=memory,
    )
    assert code == 0
    assert agent.user_messages == [
        "How do I care for the chain?",
        "How do I store the battery?",
    ]
    assert all("answer in 3 bullets" not in msg for msg in agent.user_messages)
    assert all("feedback" not in msg.lower() for msg in agent.user_messages)
    assert memory.feedback_rules() == ["answer in 3 bullets"]
    assert agent.calls[0][1] == []
    assert agent.calls[1][1] == ["answer in 3 bullets"]
    assert seen and "3 bullets" in (seen[-1].answer or "")


def test_new_session_clears_history_but_keeps_memory():
    memory = Memory(InMemoryStore())
    record_feedback(memory, "down", "be brief")
    histories: list[list[str]] = []

    def run(question: str, session: Session | None = None) -> Trace:
        assert session is not None
        histories.append([m.content for m in session.history if m.role == "user"])
        session.history.append(Message(role="user", content=question))
        session.history.append(Message(role="assistant", content="a"))
        return Trace(question=question, answer="a", stop="answer")

    task = Task.model_validate(
        {
            "id": "mem_demo",
            "kind": "memory",
            "question": "",
            "must": [],
            "tools": [],
            "relevant": [],
            "why": "two sessions",
            "sessions": [
                [{"user": "first session question"}],
                [{"user": "second session question", "check": {"must": [["a"]]}}],
            ],
        }
    )
    run_tasks(
        run,
        [task],
        repeat=1,
        write=lambda *args: None,
        available=set(),
        memory=memory,
    )
    assert histories[0] == []
    assert histories[1] == []
    assert memory.feedback_rules() == ["be brief"]
