"""In-memory `UserStore` for tests."""

from src.agent.domain.user import User


class MemoryUserStore:
    """Dict-backed users. A second save of the same id or username raises."""

    def __init__(self) -> None:
        self.rows: dict[str, User] = {}

    def save(self, user: User) -> None:
        if user.id in self.rows or any(row.username == user.username for row in self.rows.values()):
            raise ValueError(user.username)
        self.rows[user.id] = user

    def by_id(self, user_id: str) -> User | None:
        return self.rows.get(user_id)

    def by_username(self, username: str) -> User | None:
        for row in self.rows.values():
            if row.username == username:
                return row
        return None

    def has_admin(self) -> bool:
        return any(row.role == "Admin" for row in self.rows.values())

    def all(self) -> list[User]:
        return sorted(self.rows.values(), key=lambda row: row.username)

    def set_password(self, user_id: str, password_salt: str, password_hash: str) -> bool:
        user = self.rows.get(user_id)
        if user is None:
            return False
        self.rows[user_id] = user.model_copy(
            update={"password_salt": password_salt, "password_hash": password_hash}
        )
        return True
