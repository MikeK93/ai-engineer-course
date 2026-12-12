"""A second app instance reads a running job from the same Redis."""

import asyncio
import json

import fakeredis
from fastapi.testclient import TestClient

from src.agent.adapters.api_keys import load_keys
from src.agent.adapters.job_store import create, update
from src.agent.app.api import create_app


def test_second_app_reads_running_job_from_shared_redis(monkeypatch):
    server = fakeredis.FakeServer()

    def connect(url, factory=None):
        return fakeredis.FakeAsyncRedis(server=server, decode_responses=True)

    monkeypatch.setattr("src.agent.app.lifespan.connect", connect)
    env = {"REDIS_URL": "redis://example/0", "API_KEY_BUDGET_USD": "10"}
    headers = {"Authorization": "Bearer secret"}

    first = create_app(environ=env)
    with TestClient(first) as client:
        client.portal.call(load_keys, first.state.redis, ["secret"])
        job = client.portal.call(
            lambda: create(first.state.redis, kind="listing-batch", total=2)
        )
        client.portal.call(
            lambda: update(first.state.redis, job["id"], status="running", processed=1)
        )
    first_redis = first.state.redis

    raw = asyncio.run(
        fakeredis.FakeAsyncRedis(server=server, decode_responses=True).get(f"job:{job['id']}")
    )
    assert raw is not None
    assert json.loads(raw)["status"] == "running"

    second = create_app(environ=env)
    with TestClient(second) as client:
        assert second.state.redis is not first_redis
        response = client.get(f"/jobs/{job['id']}", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "running"
    assert body["processed"] == 1
    assert body["total"] == 2
    assert "checkpoint" not in body
    assert "questions" not in body
