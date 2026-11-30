"""P5.17: propose/commit token fallback. Wrong/expired/reused tokens refuse."""

from src.corpus_mcp.tokens import TokenStore


def test_valid_commit_once():
    store = TokenStore(clock=lambda: 0.0)
    args = {"title": "Rent roll", "body": "Need it."}
    token = store.propose("request_more_details", args)
    assert store.commit(token, "request_more_details", args) is None
    assert store.commit(token, "request_more_details", args) == "ERROR: unknown or reused confirmation token"


def test_wrong_args_refuse():
    store = TokenStore(clock=lambda: 0.0)
    args = {"title": "Rent roll", "body": "Need it."}
    token = store.propose("request_more_details", args)
    bad = store.commit(token, "request_more_details", {"title": "Other", "body": "Need it."})
    assert bad is not None and "match" in bad


def test_expired_refuse():
    now = {"t": 0.0}
    store = TokenStore(ttl_seconds=10.0, clock=lambda: now["t"])
    args = {"title": "Rent roll", "body": "Need it."}
    token = store.propose("request_more_details", args)
    now["t"] = 11.0
    assert store.commit(token, "request_more_details", args) == "ERROR: confirmation token expired"


def test_unknown_token_refuse():
    store = TokenStore(clock=lambda: 0.0)
    assert store.commit("nope", "request_more_details", {"title": "a", "body": "b"}).startswith(
        "ERROR: unknown"
    )
