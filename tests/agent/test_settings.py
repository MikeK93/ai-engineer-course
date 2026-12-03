"""The app switch for recording steps. Domain traces are built directly."""

from src.agent.app.settings import Settings, load_settings, steps_to_store
from src.agent.domain.trace import StepRecord

STEPS = [
    StepRecord(index=1, kind="model", name="chat"),
    StepRecord(index=2, kind="tool", name="search_corpus"),
]


def test_missing_env_records_steps():
    assert load_settings({}).record_steps is True
    assert steps_to_store(STEPS, Settings()) == STEPS


def test_off_values_store_an_empty_list():
    for raw in ("0", "false", "no", "off", " OFF "):
        settings = load_settings({"AGENT_RECORD_STEPS": raw})
        assert settings.record_steps is False
        assert steps_to_store(STEPS, settings) == []


def test_on_values_keep_the_records():
    assert load_settings({"AGENT_RECORD_STEPS": "yes"}).record_steps is True
    assert load_settings({"AGENT_RECORD_STEPS": ""}).record_steps is True
    assert steps_to_store(STEPS, Settings(record_steps=True)) == STEPS


def test_load_settings_reads_the_process_environment(monkeypatch):
    monkeypatch.delenv("AGENT_RECORD_STEPS", raising=False)
    assert load_settings().record_steps is True
    monkeypatch.setenv("AGENT_RECORD_STEPS", "0")
    assert load_settings().record_steps is False
