"""`submit_offer` stores one ledger record per normalised args + session. No key argument."""

from src.tools_core.offer import submit_offer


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
    first = submit_offer("1028 Johnson", 100, "all cash", ledger=ledger, session_id="s1")
    second = submit_offer("1028 Johnson", 100, "all cash", ledger=ledger, session_id="s1")
    assert first == "created"
    assert second == "already_created"
    assert len(ledger.records) == 1
    assert ledger.records[0]["tool"] == "submit_offer"
    assert ledger.records[0]["property"] == "1028 Johnson"
    assert ledger.records[0]["price"] == 100
    assert ledger.records[0]["terms"] == "all cash"


def test_different_price_is_a_second_record():
    ledger = MemoryLedger()
    submit_offer("1028 Johnson", 100, "all cash", ledger=ledger, session_id="s1")
    submit_offer("1028 Johnson", 200, "all cash", ledger=ledger, session_id="s1")
    assert len(ledger.records) == 2


def test_int_and_float_price_share_one_key():
    ledger = MemoryLedger()
    first = submit_offer("1028 Johnson", 100, "all cash", ledger=ledger, session_id="s1")
    second = submit_offer("1028 Johnson", 100.0, "all cash", ledger=ledger, session_id="s1")
    assert first == "created"
    assert second == "already_created"
    assert len(ledger.records) == 1


def test_surrounding_whitespace_on_property_or_terms_shares_one_key():
    ledger = MemoryLedger()
    first = submit_offer("  1028 Johnson  ", 100, "  all cash  ", ledger=ledger, session_id="s1")
    second = submit_offer("1028 Johnson", 100, "all cash", ledger=ledger, session_id="s1")
    assert first == "created"
    assert second == "already_created"
    assert len(ledger.records) == 1
    assert ledger.records[0]["property"] == "1028 Johnson"
    assert ledger.records[0]["terms"] == "all cash"


def test_submit_offer_has_no_key_parameter():
    import inspect

    params = inspect.signature(submit_offer).parameters
    assert "key" not in params
