import sqlite3
import time
from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import Connection, Engine, event
from sqlmodel import Session, SQLModel, create_engine

from app.config import Settings

BUSY_MS = 10_000  # how long a request waits for another writer
START_MS = 60_000  # how long a starting server waits for another one that is filling the database


def get_engine(settings: Settings) -> Engine:
    connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
    if settings.database_url in ("sqlite://", "sqlite:///:memory:"):
        from sqlalchemy.pool import StaticPool

        return create_engine(settings.database_url, connect_args=connect_args, poolclass=StaticPool)
    engine = create_engine(settings.database_url, connect_args=connect_args)
    if settings.database_url.startswith("sqlite"):
        event.listen(engine, "connect", _write_ahead)
    return engine


def _write_ahead(connection, _record) -> None:
    """Requests and the background notifier write at the same time. In SQLite's default mode a reader and a writer can
    wait for each other until one fails with "database is locked"; with a write-ahead log they do not."""
    until = time.monotonic() + START_MS / 1000
    while True:  # only the very first switch of a new database can be refused, and SQLite does not wait for it by itself
        try:
            connection.execute("PRAGMA journal_mode=WAL")
            break
        except sqlite3.OperationalError as e:
            if "locked" not in str(e) or time.monotonic() > until:
                raise
            time.sleep(0.05)
    connection.execute(f"PRAGMA busy_timeout={BUSY_MS}")


def begin_alone(conn: Connection) -> None:
    """For the steps of a server's start: wait longer than a request does, then hold the database until the commit."""
    conn.exec_driver_sql(f"PRAGMA busy_timeout={START_MS}")
    conn.exec_driver_sql("BEGIN IMMEDIATE")
    conn.exec_driver_sql(f"PRAGMA busy_timeout={BUSY_MS}")


def init_db(engine: Engine) -> None:
    from app.db import models  # noqa: F401

    with engine.begin() as conn:
        if engine.dialect.name == "sqlite":
            # All of it or nothing, and one server at a time: without this SQLite commits every step by itself.
            begin_alone(conn)
        SQLModel.metadata.create_all(conn)
        _add_missing_columns(conn)


def _add_missing_columns(conn: Connection) -> None:
    """Additive migration for existing databases: new model columns are added as nullable columns.
    Never drops, renames or rewrites data (grievance records are never deleted, RULE-4)."""
    from sqlalchemy import inspect, text

    insp = inspect(conn)
    tables = set(insp.get_table_names())
    for table in SQLModel.metadata.sorted_tables:
        if table.name not in tables:
            continue
        have = {c["name"] for c in insp.get_columns(table.name)}
        unique = {tuple(u["column_names"]) for u in insp.get_unique_constraints(table.name)}
        indexed = {tuple(i["column_names"]): bool(i["unique"]) for i in insp.get_indexes(table.name)}
        for col in table.columns:
            if col.name not in have:
                ddl = col.type.compile(dialect=conn.dialect)
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {ddl}'))
            if col.primary_key or (col.name,) in unique or (col.unique and indexed.get((col.name,))):
                continue
            # Also for a column that is there already: an earlier upgrade may have stopped before its index.
            if col.unique or (col.index and (col.name,) not in indexed):
                conn.execute(text(f'CREATE {"UNIQUE " if col.unique else ""}INDEX IF NOT EXISTS "ix_{table.name}_{col.name}" '
                                  f'ON "{table.name}" ("{col.name}")'))


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session:
        yield session
