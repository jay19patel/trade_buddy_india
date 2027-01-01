"""How Alembic reaches the database: on the connection `core.db` hands it at start, or the configured
file when a new revision is being written."""

from __future__ import annotations

from alembic import context
from sqlmodel import SQLModel, create_engine

from app.config import get_config
from app.core import models  # noqa: F401 - registers the tables


def run(connection) -> None:  # type: ignore[no-untyped-def]
    # SQLite cannot alter a column: a batch copies the table instead.
    context.configure(connection=connection, target_metadata=SQLModel.metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


if (given := context.config.attributes.get("connection")) is not None:
    run(given)
else:
    with create_engine(f"sqlite:///{get_config().db_path}").begin() as own:
        run(own)
