"""Gateway bodies. A bad ask body is HTTP 422. Question is required."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.agent.app.schemas import AskRequest, AskResponse


def _client() -> TestClient:
    app = FastAPI()

    @app.post("/v1/ask", response_model=AskResponse)
    def ask(body: AskRequest) -> AskResponse:
        return AskResponse(answer=body.question, stop="answer")

    return TestClient(app)


def test_malformed_body_is_422_and_question_is_required():
    client = _client()
    bad = client.post(
        "/v1/ask",
        content=b"not-json",
        headers={"content-type": "application/json"},
    )
    assert bad.status_code == 422
    missing = client.post("/v1/ask", json={})
    assert missing.status_code == 422
    unknown = client.post(
        "/v1/ask",
        json={"question": "price?", "session": {"unknown": True}},
    )
    assert unknown.status_code == 422
    ok = client.post("/v1/ask", json={"question": "price?"})
    assert ok.status_code == 200
    assert ok.json()["answer"] == "price?"
    parsed = AskRequest.model_validate({"question": "price?"})
    assert parsed.session is None
    assert parsed.autonomy == "confirm"
    with_session = AskRequest.model_validate(
        {
            "question": "price?",
            "session": {
                "session_id": "s1",
                "history": [{"role": "user", "content": "earlier"}],
            },
        }
    )
    assert with_session.session is not None
    assert with_session.session.session_id == "s1"
    assert with_session.session.history[0].content == "earlier"
