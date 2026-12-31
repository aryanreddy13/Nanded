import pytest

from tests.rules.conftest import live as _on_its_own_database  # noqa: F401  (client logged in as supervisor SUPERVISOR, app)


@pytest.fixture
def live(_on_its_own_database, tmp_path):  # noqa: F811
    """As there, and photos go into a folder of the test, not into the project's."""
    c, app = _on_its_own_database
    app.state.settings = app.state.settings.model_copy(update={"evidence_dir": tmp_path / "evidence"})
    return c, app
