"""CLI trace files. `write_trace` is the dump under evals/runs/<tag>/."""

from src.agent.adapters.structured_log import _mask_tree as shared_mask
from src.agent.adapters.trace_files import write_trace
from src.agent.domain.trace import ToolCallRecord, Trace

_EMAIL = "ada.lovelace@example.com"
_PHONE = "+380501234567"
_IPN = "1234567899"


def test_write_trace_uses_the_request_log_mask():
    from src.agent.adapters import trace_files

    assert trace_files._mask_tree is shared_mask


def test_write_trace_masks_email_phone_and_ipn(tmp_path):
    trace = Trace(
        question=f"Email {_EMAIL} about the rent.",
        answer=f"Call {_PHONE} today.",
        stop="answer",
        tool_calls=[
            ToolCallRecord(
                step=1,
                name="search_corpus",
                args={"query": "rent"},
                status="ok",
                ms=1,
                result=f"ІПН {_IPN} stays on file.",
            )
        ],
    )
    path = tmp_path / "runs" / "pii-r1.json"
    write_trace(path, trace)
    written = path.read_text(encoding="utf-8")
    assert _EMAIL not in written
    assert _PHONE not in written
    assert _IPN not in written
    assert "about the rent" in written
    assert "today" in written
    assert "stays on file" in written
    assert "[EMAIL]" in written
    assert "[PHONE]" in written
    assert "[IPN]" in written
