from fastapi.testclient import TestClient

from sga.main import app


def test_health_public():
    assert TestClient(app).get("/health").status_code == 200
