"""Admin override of one account's daily submission cap. Public API: `read`, `refresh`, `revoke`.

The cap stays in core. This stores a floor (ignore sources before it) and a same-day block.
"""

import math
from datetime import datetime, timedelta, timezone


def _floor_key(user_id: str) -> str:
    return f"submit_floor:{user_id}"


def _block_key(user_id: str, day: str) -> str:
    return f"submit_block:{user_id}:{day}"


async def read(client, user_id: str, *, now: datetime) -> tuple[datetime | None, bool]:
    """`(since, blocked)` for this UTC day. A missing floor counts from midnight."""
    moment = now.astimezone(timezone.utc)
    raw = await client.get(_floor_key(user_id))
    since = None
    if raw:
        since = datetime.fromisoformat(raw)
        if since.tzinfo is None:
            since = since.replace(tzinfo=timezone.utc)
    blocked = await client.get(_block_key(user_id, moment.date().isoformat()))
    return since, bool(blocked)


async def refresh(client, user_id: str, *, now: datetime) -> None:
    """Clear today's block and ignore sources submitted before `now`."""
    moment = now.astimezone(timezone.utc)
    await client.delete(_block_key(user_id, moment.date().isoformat()))
    await client.set(_floor_key(user_id), moment.isoformat())


async def revoke(client, user_id: str, *, now: datetime) -> None:
    """Block submissions until the next UTC midnight. Existing sources stay."""
    moment = now.astimezone(timezone.utc)
    end = datetime.combine(
        moment.date() + timedelta(days=1),
        datetime.min.time(),
        tzinfo=timezone.utc,
    )
    ttl = max(1, math.ceil((end - moment).total_seconds()))
    await client.set(_block_key(user_id, moment.date().isoformat()), "1", ex=ttl)
