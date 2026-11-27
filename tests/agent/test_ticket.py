"""A repeated details request stores one ledger record. The model has no key argument."""

from src.agent.domain.ports import LedgerPort
from src.agent.tools.ticket import REQUEST_MORE_DETAILS, TicketArgs, request_more_details


class MemoryLedger:
    def __init__(self) -> None:
        self.records: list[dict] = []

    def append(self, record: dict) -> None:
        self.records.append(dict(record))

    def find(self, key: str) -> dict | None:
        for item in self.records:
            if item.get("key") == key:
                return dict(item)
        return None


def test_same_call_twice_stores_one_record():
    ledger = MemoryLedger()
    assert isinstance(ledger, LedgerPort)
    first = request_more_details(
        "Rent roll",
        "Need the trailing twelve months.",
        ledger=ledger,
        session_id="s1",
    )
    second = request_more_details(
        "Rent roll",
        "Need the trailing twelve months.",
        ledger=ledger,
        session_id="s1",
    )
    assert first == "created"
    assert second == "already_created"
    assert len(ledger.records) == 1
    assert ledger.records[0]["key"] != "Rent roll"


def test_the_model_schema_has_no_key():
    assert set(TicketArgs.model_fields) == {"title", "body"}
    assert "key" not in TicketArgs.model_json_schema()["properties"]
    assert REQUEST_MORE_DETAILS.name == "request_more_details"
    assert REQUEST_MORE_DETAILS.side_effect is True
    assert REQUEST_MORE_DETAILS.safe is False


def test_a_different_session_is_a_second_record():
    ledger = MemoryLedger()
    request_more_details("Rent roll", "Need it.", ledger=ledger, session_id="s1")
    request_more_details("Rent roll", "Need it.", ledger=ledger, session_id="s2")
    assert len(ledger.records) == 2
