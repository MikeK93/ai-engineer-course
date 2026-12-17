"""Investor cookie for gateway tests that start a job."""

import uuid

from src.agent.adapters.api_keys import key_hash
from src.agent.app.account_cookie import ACCOUNT_COOKIE, seal
from src.agent.domain.user import User


def attach_investor(app, client, *, digest: str | None = None) -> str:
    """Store one Investor and select that account. Returns the user id."""
    user_id = uuid.uuid4().hex
    user = User(
        id=user_id,
        username=f"inv-{user_id[:12]}",
        password_salt="ab" * 16,
        password_hash="cd" * 32,
        role="Investor",
        key_hash=digest or key_hash(user_id),
    )
    app.state.user_store.save(user)
    client.cookies.set(ACCOUNT_COOKIE, seal(user_id, app.state.account_secret))
    return user_id
