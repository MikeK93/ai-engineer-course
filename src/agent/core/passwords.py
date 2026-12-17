"""Password salt and hash. Public API: `hash_password`, `password_ok`.

Stdlib PBKDF2. The password itself is not stored.
"""

import hashlib
import hmac
import secrets

_ROUNDS = 120_000


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    """Return `(salt_hex, hash_hex)`. A missing salt is a new one."""
    salt_hex = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt_hex), _ROUNDS
    )
    return salt_hex, digest.hex()


def password_ok(user, password: str) -> bool:
    """True when `password` matches the stored salt and hash."""
    _salt, digest = hash_password(password, user.password_salt)
    return hmac.compare_digest(digest, user.password_hash)
