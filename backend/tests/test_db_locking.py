"""An open read must not stop another connection from saving (the notifier writes while requests are being answered)."""
from sqlalchemy import text

from app.config import Settings
from app.db.session import get_engine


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
