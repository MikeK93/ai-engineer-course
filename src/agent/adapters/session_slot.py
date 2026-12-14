"""One active turn per server session. Public API: `SessionSlot`.

The key is owner-scoped. Renewal and release change the key only while this
token still owns it (`WATCH` / `MULTI`). The slot does not copy SQLite; two
processes share history only when they open the same `SESSION_DB` file.
"""

from __future__ import annotations

from collections.abc import Callable

from redis.exceptions import WatchError


class SessionSlot:
    """Redis lock for one owner and one session id."""

    def __init__(self, redis, owner: str, session_id: str, token: str, *, ttl: int = 30) -> None:
        self.redis = redis
        self.owner = owner
        self.session_id = session_id
        self.token = token
        self.ttl = ttl
        self.key = f"session:{owner}:{session_id}:slot"

    async def acquire(self) -> bool:
        """True when this token holds the slot. False when another owner holds it."""
        return bool(await self.redis.set(self.key, self.token, nx=True, ex=self.ttl))

    async def renew(self) -> bool:
        """Extend the TTL if this token still owns the key."""
        return await self._change(lambda pipe: pipe.expire(self.key, self.ttl))

    async def release(self) -> None:
        """Delete the key only if this token still owns it."""
        await self._change(lambda pipe: pipe.delete(self.key))

    async def owns(self) -> bool:
        """True when Redis still stores this token."""
        return await self.redis.get(self.key) == self.token

    async def _change(self, queue: Callable) -> bool:
        """Apply `queue` only while this token is the value. False if it is not."""
        for _ in range(5):
            async with self.redis.pipeline() as pipe:
                try:
                    await pipe.watch(self.key)
                    if await pipe.get(self.key) != self.token:
                        return False
                    pipe.multi()
                    queue(pipe)
                    await pipe.execute()
                    return True
                except WatchError:
                    continue
        return False
