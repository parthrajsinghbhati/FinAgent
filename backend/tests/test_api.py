from fastapi.testclient import TestClient

from finagent.main import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_catalog_search_validation():
    response = client.get("/v1/issuers", params={"q": "x" * 101})
    assert response.status_code == 422
