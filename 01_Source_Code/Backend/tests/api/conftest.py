import pytest

from app.config import Settings
from app.main import create_app
from tests.auth import staff_client


@pytest.fixture
def client(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'api.db'}", hmac_secret="t")
    app = create_app(settings, seed=True)
    with staff_client(app) as c:
        yield c
