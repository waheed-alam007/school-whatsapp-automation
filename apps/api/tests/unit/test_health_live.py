from app.main import app
from fastapi.testclient import TestClient

client = TestClient(app)


def test_health_live_returns_200_and_request_id() -> None:
    response = client.get("/health/live", headers={"X-Request-Id": "test-request-id"})
    assert response.status_code == 200
    assert response.headers["X-Request-Id"] == "test-request-id"
    assert response.content == b""
