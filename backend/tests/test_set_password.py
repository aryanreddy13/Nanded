from sqlmodel import Session, select

from app.auth import check_password
from app.config import Settings
from app.db.models import OfficerCredential
from app.db.session import get_engine
from app.set_password import main


def test_sets_one_officer_and_refuses_unknown_or_short(tmp_path, monkeypatch, capsys):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'p.db'}", hmac_secret="t")
    monkeypatch.setenv("OFFICER_PASSWORD", "a-long-password")
    assert main(["--officer", "D001-O1"], settings) == 0
    assert main(["--officer", "D999-O9"], settings) == 1
    monkeypatch.setenv("OFFICER_PASSWORD", "short")
    assert main(["--officer", "D001-O2"], settings) == 1
    with Session(get_engine(settings)) as s:
        assert check_password(s, "district", "D001-O1", "a-long-password")
        assert len(s.exec(select(OfficerCredential)).all()) == 1
    assert "a-long-password" not in capsys.readouterr().out
