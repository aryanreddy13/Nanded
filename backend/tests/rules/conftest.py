import pytest

from app.config import Settings
from app.llm.fake import FakeLLM
from app.main import create_app
from tests.auth import staff_client


@pytest.fixture
def live(tmp_path):
    """(client logged in as a supervisor, app) on its own database file; the app is never restarted in a test."""
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'policy.db'}", hmac_secret="t", llm_provider="fake"), seed=True, llm=FakeLLM({}))
    with staff_client(app) as c:
        app.state.rules.base = app.state.domain = app.state.domain.model_copy(update={"questions_off": ()})  # how questions work, whichever are turned off
        yield c, app
