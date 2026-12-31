from sqlmodel import Session, select

from app.auth import check_password
from app.config import Settings
from app.db.models import OfficerCredential
from app.db.session import get_engine
from app.set_password import main


def test_sets_one_officer_and_refuses_unknown_or_short(tmp_path, monkeypatch, capsys):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'p.db'}", hmac_secret="t")
    monkeypatch.setenv("OFFICER_PASSWORD", "a-long-password")
    assert main(["--officer", "SUPERVISOR"], settings) == 0
    assert main(["--officer", "D999"], settings) == 1
    monkeypatch.setenv("OFFICER_PASSWORD", "short")
    assert main(["--officer", "D001"], settings) == 1
    with Session(get_engine(settings)) as s:
        assert check_password(s, "district", "SUPERVISOR", "a-long-password")
        assert len(s.exec(select(OfficerCredential)).all()) == 1
    said = capsys.readouterr().out
    assert "a-long-password" not in said and "D001        Supervisor (district)" in said


def test_missing_sets_only_what_nobody_has_set(tmp_path, monkeypatch):
    from sqlmodel import Session

    from app.auth import check_password
    from app.config import Settings
    from app.db.session import get_engine
    from app.set_password import main

    settings = Settings(database_url=f"sqlite:///{tmp_path / 'm.db'}", hmac_secret="t")
    monkeypatch.setenv("OFFICER_PASSWORD", "the first password")
    assert main(["--officer", "SUPERVISOR"], settings) == 0
    monkeypatch.setenv("OFFICER_PASSWORD", "the second password")
    assert main(["--missing"], settings) == 0
    with Session(get_engine(settings)) as s:
        assert check_password(s, "district", "SUPERVISOR", "the first password")  # untouched
        assert check_password(s, "district", "D001", "the second password")
    assert main(["--missing"], settings) == 0  # nothing left to do


def test_the_account_is_named_by_what_is_typed_at_the_login(tmp_path, monkeypatch):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'l.db'}", hmac_secret="t")
    monkeypatch.setenv("OFFICER_PASSWORD", "for the supervisor")
    assert main(["--account", "D001"], settings) == 0
    monkeypatch.setenv("OFFICER_PASSWORD", "for public works")
    assert main(["--account", "D002"], settings) == 0
    with Session(get_engine(settings)) as s:
        assert check_password(s, "district", "SUPERVISOR", "for the supervisor")
        assert check_password(s, "district", "D001", "for public works")
        assert len(s.exec(select(OfficerCredential)).all()) == 2
