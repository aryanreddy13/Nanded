"""An open read must not stop another connection from saving (the notifier writes while requests are being answered)."""
import sqlite3
import threading

from sqlalchemy import text

from app.config import Settings
from app.db import session
from app.db.seed import seed_if_needed
from app.db.session import get_engine
from app.domain.loader import load_domain


def test_a_write_is_saved_while_another_connection_is_reading(tmp_path):
    engine = get_engine(Settings(database_url=f"sqlite:///{tmp_path / 'x.db'}", hmac_secret="t"))
    with engine.begin() as c:
        c.execute(text("create table t (n integer)"))
        c.execute(text("insert into t values (1), (2), (3)"))
    reader = engine.raw_connection()
    try:
        rows = reader.cursor().execute("select n from t")
        assert rows.fetchone() == (1,)  # the read is still open
        with engine.connect() as c:
            c.execute(text("PRAGMA busy_timeout=200"))
            c.execute(text("insert into t values (4)"))
            c.commit()
        assert rows.fetchall() == [(2,), (3,)]
    finally:
        reader.close()
        engine.dispose()


def test_a_starting_server_waits_for_another_that_is_filling_the_database(tmp_path, monkeypatch):
    """The first server may need longer than a request may wait; the second must not give up starting."""
    monkeypatch.setattr(session, "BUSY_MS", 100)
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'x.db'}", hmac_secret="t")
    engine, domain = get_engine(settings), load_domain("district", settings.repo_root)
    other = sqlite3.connect(tmp_path / "x.db", isolation_level=None, check_same_thread=False)
    try:
        for step in (lambda: session.init_db(engine), lambda: seed_if_needed(engine, domain)):
            other.execute("BEGIN IMMEDIATE")
            release = threading.Timer(1, lambda: other.execute("COMMIT"))
            release.start()
            step()
            release.join()
        with engine.connect() as c:
            assert c.execute(text("PRAGMA busy_timeout")).scalar() == 100  # a request waits no longer than before
    finally:
        other.close()
        engine.dispose()
