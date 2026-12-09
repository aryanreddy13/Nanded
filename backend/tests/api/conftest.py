import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def client(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'api.db'}", hmac_secret="t")
    app = create_app(settings, seed=True)
    with TestClient(app) as c:
        yield c
