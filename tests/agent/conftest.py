"""Keep gateway JSONL off the real `evals/runs/gateway` tree during tests."""

import pytest


@pytest.fixture(autouse=True)
def gateway_log_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("GATEWAY_LOG_DIR", str(tmp_path / "gateway"))
