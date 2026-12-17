"""One account. Public API: `User`, `Role`.

A user has one username, one role, and one key hash. The password is a salt
and a hash. The raw API key is not a field on this record.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict

Role = Literal["Investor", "Broker", "Admin"]


class User(BaseModel):
    """Stored account. `password_hash` is not the password. `key_hash` is not the raw key."""

    model_config = ConfigDict(extra="forbid")

    id: str
    username: str
    password_salt: str
    password_hash: str
    role: Role
    key_hash: str
