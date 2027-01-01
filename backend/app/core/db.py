"""SQLite engine and sessions.

Two processes use the file: the API and the Celery worker. WAL lets the dashboard read while the
worker writes, and a writer that finds the other writing waits (`busy_timeout`) instead of failing.
"""

from __future__ import annotations

import fcntl
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config as AlembicConfig
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import event, inspect
from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, create_engine

from app.core import models  # noqa: F401 - registers the tables

_engine: Engine | None = None
MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"


def init_db(path: str) -> Engine:
    global _engine
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    url = "sqlite://" if path == ":memory:" else f"sqlite:///{path}"
    kwargs: dict[str, Any] = {"connect_args": {"check_same_thread": False}}
    if path == ":memory:":
        from sqlalchemy.pool import StaticPool

        kwargs["poolclass"] = StaticPool  # one shared in-memory database, not one per connection
    engine = create_engine(url, **kwargs)

    @event.listens_for(engine, "connect")
    def _pragmas(conn: Any, _record: Any) -> None:
        cur = conn.cursor()
        cur.execute("PRAGMA busy_timeout=30000")
        cur.execute("PRAGMA auto_vacuum=INCREMENTAL")  # only takes on a new file, before its first table
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    if path == ":memory:":
        SQLModel.metadata.create_all(engine)
    else:
        with Path(f"{path}.init.lock").open("w") as lock:  # the API and the worker may start together
            fcntl.flock(lock, fcntl.LOCK_EX)
            _migrate(engine, path)
    _engine = engine
    return engine


def _migrate(engine: Engine, path: str) -> None:
    """Bring the tables up to the newest revision. A database with anything in it is copied first."""
    cfg = AlembicConfig()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    with engine.connect() as conn:
        now, newest = MigrationContext.configure(conn).get_current_revision(), ScriptDirectory.from_config(cfg).get_current_head()
        in_use = bool(inspect(conn).get_table_names())
    if now == newest:
        return
    if in_use:
        source, copy = sqlite3.connect(path), sqlite3.connect(f"{path}.before-{newest}.db")
        try:
            source.backup(copy)  # consistent even with a write-ahead log beside the file
        finally:
            source.close()
            copy.close()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")


def maintain(pages: int = 4000) -> dict[str, int]:
    """Daily upkeep for a database meant to run for years: give back up to `pages` free pages, fold
    the write-ahead log into the file and truncate it, and refresh the planner's statistics.

    On the driver's own cursor, drained: SQLite frees one page per step of `incremental_vacuum`, and
    a result closed after its first step (as SQLAlchemy closes one that returns no rows) frees one."""
    if _engine is None:
        raise RuntimeError("init_db() has not run")
    raw = _engine.raw_connection()
    try:
        cur = raw.driver_connection.cursor()
        free = int(cur.execute("PRAGMA freelist_count").fetchone()[0])
        cur.execute(f"PRAGMA incremental_vacuum({int(pages)})").fetchall()
        cur.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
        cur.execute("PRAGMA optimize").fetchall()
        left = int(cur.execute("PRAGMA freelist_count").fetchone()[0])
    finally:
        raw.close()
    return {"freed_pages": free - left, "free_pages": left}


@contextmanager
def session() -> Iterator[Session]:
    if _engine is None:
        raise RuntimeError("init_db() has not run")
    with Session(_engine, expire_on_commit=False) as s:
        yield s


def kv_get(key: str, default: Any = None) -> Any:
    from app.core.models import KV

    with session() as s:
        row = s.get(KV, key)
        return default if row is None else row.value


def kv_set(key: str, value: Any) -> None:
    from app.core.models import KV

    with session() as s:
        s.merge(KV(key=key, value=value))
        s.commit()
