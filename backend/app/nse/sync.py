"""Bring the database up to date with NSE.

Idempotent: every dataset-day has a `Fetch` row, and one that is `ok` is never asked for again, so a run
that was cut short, or a day whose file came late, is finished by the next. Each file is kept as NSE
served it (`raw_dir`) once it has been read successfully.
"""

from __future__ import annotations

import gzip
import logging
import time
from collections.abc import Callable, Collection
from datetime import date, timedelta
from pathlib import Path

from sqlmodel import col, func, select

from app.config import get_config
from app.core.db import session
from app.core.models import Fetch
from app.market.calendar import today
from app.nse import validate
from app.nse.client import NotPublished, NseClient
from app.nse.datasets import DAILY, LAST_DAY, LATEST, Dataset

log = logging.getLogger(__name__)

# NSE serves an older file for a day it has none of. On the day itself, or the next, that may only mean
# "not yet"; two days on it means the market was closed.
CLOSED_AFTER_DAYS = 2


def raw_path(dataset: str, day: date, ext: str) -> Path:
    suffix = ext if ext == "zip" else f"{ext}.gz"
    return get_config().raw_dir / dataset / str(day.year) / f"{day:%Y%m%d}.{suffix}"


def read_raw(dataset: str, day: date, ext: str) -> bytes:
    raw = raw_path(dataset, day, ext).read_bytes()
    return raw if ext == "zip" else gzip.decompress(raw)


def _mark(dataset: str, day: date, status: str, rows: int = 0, error: str = "") -> str:
    with session() as s:
        s.merge(Fetch(dataset=dataset, day=day, status=status, rows=rows, at=time.time(), error=error[:300]))
        s.commit()
    return status


def fetch(client: NseClient, ds: Dataset, day: date) -> str:
    """One file, read, stored and kept. Returns the status it was left in; never raises for one bad file."""
    try:
        raw = client.get(ds.url(day))
        rows = ds.read(raw, day)
        if not rows and not ds.empty_ok:
            raise ValueError("the file has no rows")
        if ds in DAILY:
            validate.refuse(ds.name, rows, day)
        with session() as s:
            if rows:
                ds.store(s, rows)
            s.commit()
        path = raw_path(ds.name, day, ds.ext)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw if ds.ext == "zip" else gzip.compress(raw))
        return _mark(ds.name, day, "ok", len(rows))
    except NotPublished as exc:
        return _mark(ds.name, day, "waiting", error=str(exc))
    except Exception as exc:
        log.exception("nse_fetch_failed dataset=%s day=%s", ds.name, day)
        return _mark(ds.name, day, "error", error=f"{type(exc).__name__}: {exc}")


def _status(day: date) -> dict[str, str]:
    with session() as s:
        return {f.dataset: f.status for f in s.exec(select(Fetch).where(Fetch.day == day)).all()}


def sync_day(client: NseClient, day: date, names: Collection[str] = ()) -> None:
    """The day's files that are not in yet; only those of `names` when given."""
    have = _status(day)
    first = DAILY[0]
    if have.get(first.name) == "closed":
        return
    if have.get(first.name) != "ok":
        status = fetch(client, first, day)
        if status == "waiting" and (today() - day).days >= CLOSED_AFTER_DAYS:
            _mark(first.name, day, "closed")
        if status != "ok":
            return
    for ds in DAILY[1:]:
        if have.get(ds.name) != "ok" and day >= ds.since and (not names or ds.name in names):
            fetch(client, ds, day)


def history(days: int, names: Collection[str], client: NseClient, progress: Callable[[str], None] = lambda _: None) -> str:
    """Older days for the backtest: these files only, and the splits and bonuses of the whole period first,
    as without them an old price cannot be compared with today's."""
    end = today()
    for ds in (d for d in LATEST if d.name.endswith("_actions")):
        for back in range(0, days, 400):  # NSE's list is asked for about fourteen months at a time
            rows = ds.read(client.get(ds.url(end - timedelta(days=back))), end)
            with session() as s:
                if rows:
                    ds.store(s, rows)
                s.commit()
    for back in range(days):
        sync_day(client, end - timedelta(days=back), names)
        if back % 10 == 9:
            progress(f"{back + 1} of {days} days")
    return f"prices of the last {days} days are in"


def missing(day: date, names: Collection[str] = ()) -> list[str]:
    """The day's files that are not in yet; only those of `names` when given."""
    have = _status(day)
    return [ds.label for ds in DAILY if day >= ds.since and (not names or ds.name in names) and have.get(ds.name) != "ok"]


def last_trading_day() -> date | None:
    with session() as s:
        return s.exec(select(func.max(Fetch.day)).where(Fetch.dataset == "prices", Fetch.status == "ok")).one()


def days_to_look_back(least: int, most: int) -> int:
    """`least`, or further when a day after the first stored one was never settled: the machine was off."""
    with session() as s:
        settled = set(s.exec(select(Fetch.day).where(Fetch.dataset == "prices", col(Fetch.status).in_(("ok", "closed")))).all())
    for back in range(most - 1, least - 1, -1):
        day = today() - timedelta(days=back)
        if settled and min(settled) < day and day not in settled:
            return back + 1
    return least


def sync(days: int, client: NseClient | None = None, progress: Callable[[str], None] = lambda _: None) -> str:
    """The last `days` calendar days, newest first, then the current lists. Weekends are asked for too:
    NSE holds special sessions on them."""
    own = client is None
    client = client or NseClient()
    started, end = time.time(), today()
    try:
        for back in range(days):
            sync_day(client, end - timedelta(days=back))
            if back % 10 == 9:
                progress(f"{back + 1} of {days} days")
        for ds in LATEST:
            fetch(client, ds, end)
        if last := last_trading_day():
            have = _status(last)
            for ds in LAST_DAY:
                if have.get(ds.name) != "ok":
                    fetch(client, ds, last)
    finally:
        if own:
            client.close()
    with session() as s:
        touched = s.exec(select(Fetch).where(col(Fetch.at) >= started)).all()
    failed = sorted({f.dataset for f in touched if f.status == "error"})
    if failed:
        raise RuntimeError(f"could not read: {', '.join(failed)}")
    return f"{sum(f.status == 'ok' for f in touched)} files, {sum(f.rows for f in touched):,} rows"
