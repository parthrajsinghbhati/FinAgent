from fastapi.testclient import TestClient

from finagent.main import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_removed_market_routes():
    assert client.get("/v1/issuers").status_code == 404
    assert client.get("/v1/catalog").status_code == 404
