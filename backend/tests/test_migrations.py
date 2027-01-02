"""An old database is upgraded with its data, and the revisions and the models say the same."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlmodel import SQLModel

from app.core import db
from app.core.db import init_db, kv_get, kv_set


def test_the_revisions_make_what_the_models_say(tmp_path: Path) -> None:
    engine = init_db(str(tmp_path / "new.db"))
    with engine.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn), SQLModel.metadata) == []
    assert not list(tmp_path.glob("*.before-*"))  # nothing was there to copy


def test_a_database_from_before_revisions_keeps_its_rows_and_is_copied_first(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE kv (key VARCHAR PRIMARY KEY, value JSON);
        INSERT INTO kv VALUES ('kept', '"yes"');
        CREATE TABLE security (symbol VARCHAR PRIMARY KEY, name VARCHAR);
        INSERT INTO security VALUES ('SBIN', 'State Bank');
    """)
    old.close()
    engine = init_db(str(path))
    assert kv_get("kept") == "yes"
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT name, surveillance, fno_ban FROM security").all() == [("State Bank", "", 0)]
        assert conn.exec_driver_sql("SELECT count(*) FROM calendarday").scalar() == 10
    (copy,) = tmp_path.glob("old.db.before-*.db")
    assert sqlite3.connect(copy).execute("SELECT name FROM security").fetchall() == [("State Bank",)]
    init_db(str(path))  # again: nothing to do
    assert len(list(tmp_path.glob("old.db.before-*.db"))) == 1


def test_a_daily_copy_is_whole_private_and_only_the_newest_are_kept(tmp_path: Path) -> None:
    kv_set("kept", "yes")  # in the database of conftest, tmp_path/test.db
    folder = tmp_path / "backups"
    folder.mkdir()
    for n in range(1, 5):
        (folder / f"test-2026-12-0{n}.db").touch()
    name = db.backup()
    assert [p.name for p in sorted(folder.iterdir())] == ["test-2026-12-03.db", "test-2026-12-04.db", name]
    assert sqlite3.connect(folder / name).execute("SELECT value FROM kv WHERE key = 'kept'").fetchall() == [('"yes"',)]
    assert {(f.stat().st_mode & 0o777) for f in (folder / name, tmp_path / "test.db")} == {0o600}
