"""JSON memory store survives a new process/instance."""

from pathlib import Path

from src.agent.adapters.json_memory_store import JsonMemoryStore
from src.agent.core.memory import Memory
from src.agent.domain.ports import MemoryStorePort


def test_json_memory_store_satisfies_port(tmp_path: Path):
    store = JsonMemoryStore(tmp_path / "memory.json")
    assert isinstance(store, MemoryStorePort)


def test_write_restart_read(tmp_path: Path):
    path = tmp_path / "memory.json"
    first = Memory(JsonMemoryStore(path))
    first.remember("focus_property", "20 Ohltown Rd")
    first.remember("currency_unit", "usd")

    again = Memory(JsonMemoryStore(path))
    assert again.profile() == {"focus_property": "20 Ohltown Rd", "currency_unit": "USD"}


def test_missing_file_loads_empty(tmp_path: Path):
    store = JsonMemoryStore(tmp_path / "missing.json")
    assert store.load() == {}


def test_corrupt_json_loads_empty(tmp_path: Path):
    path = tmp_path / "broken.json"
    path.write_text("{not json", encoding="utf-8")
    store = JsonMemoryStore(path)
    assert store.load() == {}
