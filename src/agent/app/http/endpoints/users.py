"""POST /users. An Admin creates one account. The raw key is not in the response."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from src.agent.adapters.api_keys import mint_key_hash
from src.agent.app.http.utils.deps import account_of, product_role
from src.agent.core.accounts import AccountError, register
from src.agent.domain.user import Role

router = APIRouter()


class NewUser(BaseModel):
    """Username, password, and one role. The server mints the key hash."""

    model_config = ConfigDict(extra="forbid")

    username: str
    password: str
    role: Role


@router.post("/users")
async def add_user(body: NewUser, request: Request):
    account = account_of(request)
    if account is None or product_role(request) != "Admin":
        return JSONResponse({"error": "admin required"}, status_code=403)
    try:
        user = register(
            request.app.state.user_store,
            account,
            username=body.username,
            password=body.password,
            role=body.role,
            key_hash=mint_key_hash(),
        )
    except AccountError as exc:
        status = 409 if exc.reason == "taken" else 400
        return JSONResponse({"error": exc.reason}, status_code=status)
    return {"username": user.username, "role": user.role}
