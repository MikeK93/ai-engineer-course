"""Keep gateway JSONL off the real `evals/runs/gateway` tree during tests.

Seed or read the shared Redis client with ``client.portal.call`` while the
TestClient is open. ``asyncio.run`` uses another loop; hiredis then rejects
the next command on the app loop.
"""

import pytest


@pytest.fixture(autouse=True)
def gateway_log_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("GATEWAY_LOG_DIR", str(tmp_path / "gateway"))
