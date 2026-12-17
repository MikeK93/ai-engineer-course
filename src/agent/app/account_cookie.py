"""Signed account cookie. Public API: `ACCOUNT_COOKIE`, `seal`, `open_seal`.

The value is the user id plus a mac. It is not the API key and not the password.
"""

import hashlib
import hmac

ACCOUNT_COOKIE = "account"


def seal(user_id: str, secret: str) -> str:
    """Cookie value for this user id. `secret` stays on the server."""
    mac = hmac.new(secret.encode(), user_id.encode(), hashlib.sha256).hexdigest()
    return f"{user_id}.{mac}"


def open_seal(token: str, secret: str) -> str | None:
    """User id when `token` matches `secret`. None when it is missing or forged."""
    user_id, dot, mac = token.rpartition(".")
    if not dot or not user_id:
        return None
    expected = hmac.new(secret.encode(), user_id.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(mac, expected):
        return None
    return user_id
