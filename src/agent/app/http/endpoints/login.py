"""Account cookie. POST /login sets it, GET /me reads it, POST /logout clears it.

The raw key is not in the response. The stored role is Admin, Broker, or Investor.
GET /me returns that role in lower case.
"""

from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from src.agent.app.account_cookie import ACCOUNT_COOKIE, seal
from src.agent.app.http.utils.deps import account_of
from src.agent.core.passwords import password_ok

router = APIRouter()


@router.post("/login")
async def login(request: Request):
    form = parse_qs((await request.body()).decode(), keep_blank_values=True)
    username = (form.get("username") or [""])[0]
    password = (form.get("password") or [""])[0]
    user = request.app.state.user_store.by_username(username)
    if user is None or not password_ok(user, password):
        return JSONResponse({"error": "unknown user"}, status_code=401)
    response = JSONResponse({"username": user.username, "role": user.role})
    # shortcut: cookie is not Secure, set Secure when the gateway is HTTPS-only
    response.set_cookie(
        ACCOUNT_COOKIE,
        seal(user.id, request.app.state.account_secret),
        httponly=True,
        samesite="lax",
        path="/",
    )
    return response


@router.get("/me")
async def me(request: Request):
    account = account_of(request)
    if account is None:
        return JSONResponse({"error": "sign in required"}, status_code=401)
    return {"username": account.username, "role": account.role.lower()}


@router.post("/logout")
async def logout():
    response = Response(status_code=204)
    response.delete_cookie(ACCOUNT_COOKIE, path="/", httponly=True, samesite="lax")
    return response