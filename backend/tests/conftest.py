"""A fresh database per test. No test touches the network or Redis."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from app.config import Config, get_config
from app.core.db import init_db


@pytest.fixture(autouse=True)
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))  # the raw files go beside it
    get_config.cache_clear()
    init_db(Config().db_path)
    yield
    get_config.cache_clear()
