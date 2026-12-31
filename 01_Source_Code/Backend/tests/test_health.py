from fastapi.testclient import TestClient

from app.main import create_app


def test_health_reports_app_name():
    client = TestClient(create_app())
    assert client.get("/health").json() == {
        "status": "ok",
        "app": "Nyaya Setu",
        "domain": "district",
        "photo_check": False,
    }
