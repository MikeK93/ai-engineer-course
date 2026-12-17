"""Daily key budget. Over the cap is HTTP 402. 429 stays the rate-limit signal."""

import asyncio
import json
import os

import fakeredis

from src.agent.adapters.api_keys import key_hash
from src.agent.adapters.key_budget import charge


def test_spend_that_reaches_cap_is_402_json():
    raw = "budget-token"
    digest = key_hash(raw)
    day = "2026-12-07"

    async def body() -> None:
        client = fakeredis.FakeAsyncRedis(decode_responses=True)
        under = await charge(client, digest, 9, cap_usd=10, day=day)
        assert under.status == 200
        reached = await charge(client, digest, 1, cap_usd=10, day=day)
        assert reached.status == 402
        assert reached.status != 429
        json.dumps(reached.body)
        assert reached.body["error"] == "daily key budget exceeded"
        assert reached.body["cap_usd"] == 10
        names = await client.keys("*")
        assert names
        assert all(digest in name and raw not in name for name in names)

        tokens = await charge(
            client, digest, 0, cap_usd=10, day="2026-12-08", tokens=3, token_cap=3
        )
        assert tokens.status == 402

        os.environ["API_KEY_BUDGET_DISABLED"] = "1"
        try:
            skipped = await charge(client, digest, 50, cap_usd=10, day="2026-12-09")
        finally:
            del os.environ["API_KEY_BUDGET_DISABLED"]
        assert skipped.status == 200
        assert await client.get(f"budget:{digest}:2026-12-09") is None

    asyncio.run(body())


def test_cap_is_key_spend_plus_browser_spend():
    digest = key_hash("budget-token")
    day = "2026-12-07"

    async def body() -> None:
        client = fakeredis.FakeAsyncRedis(decode_responses=True)
        key = await charge(
            client, digest, 6, cap_usd=10, day=day, user_id="broker-1", bucket="key"
        )
        browser = await charge(
            client, digest, 3, cap_usd=10, day=day, user_id="broker-1", bucket="browser"
        )
        assert key.status == 200
        assert browser.status == 200
        assert browser.spent_usd == 9
        over = await charge(
            client, digest, 2, cap_usd=10, day=day, user_id="broker-1", bucket="browser"
        )
        assert over.status == 402
        assert over.body["spent_usd"] == 11

    asyncio.run(body())
