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


def test_missing_sets_only_what_nobody_has_set(tmp_path, monkeypatch):
    from sqlmodel import Session

    from app.auth import check_password
    from app.config import Settings
    from app.db.session import get_engine
    from app.set_password import main

    settings = Settings(database_url=f"sqlite:///{tmp_path / 'm.db'}", hmac_secret="t")
    monkeypatch.setenv("OFFICER_PASSWORD", "the first password")
    assert main(["--officer", "D001-O1"], settings) == 0
    monkeypatch.setenv("OFFICER_PASSWORD", "the second password")
    assert main(["--missing"], settings) == 0
    with Session(get_engine(settings)) as s:
        assert check_password(s, "district", "D001-O1", "the first password")  # untouched
        assert check_password(s, "district", "D019-S1", "the second password")
    assert main(["--missing"], settings) == 0  # nothing left to do
