"""JSONL ledger roundtrip. The path comes from the environment."""

import json
from pathlib import Path

from src.agent.adapters.jsonl_ledger import ListingsRequestJsonStore
from src.agent.domain.ports import LedgerPort


def test_append_find_roundtrip_in_a_temp_dir(tmp_path):
    path = tmp_path / "out" / "tickets.jsonl"
    ledger = ListingsRequestJsonStore(path)
    assert isinstance(ledger, LedgerPort)
    assert ledger.find("k1") is None
    ledger.append({"key": "k1", "title": "Rent roll", "body": "Need it."})
    assert ledger.find("k1") == {"key": "k1", "title": "Rent roll", "body": "Need it."}
    assert ledger.find("missing") is None
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["title"] == "Rent roll"


def test_path_comes_from_tickets_path(tmp_path):
    dest = tmp_path / "custom.jsonl"
    ledger = ListingsRequestJsonStore.from_env({"TICKETS_PATH": str(dest)})
    ledger.append({"key": "k9", "title": "A"})
    assert dest.is_file()
    assert ListingsRequestJsonStore.from_env({}).path == Path("output/tickets.jsonl")
