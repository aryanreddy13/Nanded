from pathlib import Path

from app.config import REPO_ROOT, Settings


def test_relative_sqlite_path_anchored_to_repo_root():
    s = Settings(database_url="sqlite:///./nyaya.db", hmac_secret="t")
    assert s.database_url == "sqlite:///" + (REPO_ROOT / "nyaya.db").as_posix()


def test_default_db_is_repo_root():
    s = Settings(_env_file=None, hmac_secret="t", database_url=Settings.model_fields["database_url"].default)
    assert Path(s.database_url.removeprefix("sqlite:///")) == REPO_ROOT / "nyaya.db"


def test_memory_and_absolute_urls_unchanged(tmp_path):
    assert Settings(database_url="sqlite://", hmac_secret="t").database_url == "sqlite://"
    absolute = f"sqlite:///{(tmp_path / 'x.db').as_posix()}"
    assert Settings(database_url=absolute, hmac_secret="t").database_url == absolute
    pg = "postgresql://u@h/db"
    assert Settings(database_url=pg, hmac_secret="t").database_url == pg
