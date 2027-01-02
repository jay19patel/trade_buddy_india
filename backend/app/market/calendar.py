"""Which days NSE's cash market trades, and when. Weekends are closed; every other exception is a
`CalendarDay`: NSE's holiday list, and what the owner entered over it."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlmodel import col, select

from app import settings
from app.core.db import session
from app.core.models import CalendarDay
from app.errors import NotFound, Refused

IST = ZoneInfo("Asia/Kolkata")


def today() -> date:
    return datetime.now(IST).date()


@dataclass(frozen=True)
class Hours:
    opens: time
    closes: time
    fno_closes: time  # stocks traded in F&O: continuous trading ends, the closing auction follows
    auction_ends: time


def _row(day: date) -> CalendarDay | None:
    with session() as s:
        return s.get(CalendarDay, day)


def trading_day(day: date) -> bool:
    """A full session. A special one (Muhurat) is an hour or so: no plan is made for it."""
    row = _row(day)
    return row.kind == "full" if row else day.weekday() < 5


def has_session(day: date) -> bool:
    """Any session at all: NSE publishes the day's files."""
    row = _row(day)
    return row.kind != "closed" if row else day.weekday() < 5


def sessions(first: date, last: date) -> int:
    """How many days from `first` to `last`, both included, had a session."""
    with session() as s:
        listed = {d.day: d.kind != "closed" for d in s.exec(select(CalendarDay).where(col(CalendarDay.day).between(first, last))).all()}
    days = (first + timedelta(days=i) for i in range((last - first).days + 1))
    return sum(listed.get(d, d.weekday() < 5) for d in days)


def next_trading_day(after: date) -> date:
    day = after + timedelta(days=1)
    while not trading_day(day):
        day += timedelta(days=1)
    return day


def hours(day: date) -> Hours | None:
    """None when closed, or when a special session's times are not entered yet."""
    if not has_session(day):
        return None
    row = _row(day)
    if row and row.kind == "special":
        if not row.opens or not row.closes:
            return None
        opens, closes = time.fromisoformat(row.opens), time.fromisoformat(row.closes)
        return Hours(opens, closes, closes, closes)
    s = settings.load()
    return Hours(*(time.fromisoformat(x) for x in (s.market_opens, s.market_closes, s.fno_closes, s.auction_ends)))


# -- the owner's changes ----------------------------------------------------------------------------------


def save(day: date, name: str, kind: str, opens: str | None, closes: str | None) -> None:
    if kind != "special":
        opens = closes = None
    elif bool(opens) != bool(closes) or (opens and closes and opens >= closes):
        raise Refused("a special session needs both times, the opening before the close, or neither yet")
    with session() as s:
        row = s.get(CalendarDay, day) or CalendarDay(day=day, name=name, kind=kind)
        row.name, row.kind, row.opens, row.closes, row.by_hand = name, kind, opens, closes, True
        s.add(row)
        s.commit()


def remove(day: date) -> None:
    with session() as s:
        row = s.get(CalendarDay, day)
        if row is None:
            raise NotFound("this day is not in the calendar")
        if row.nse:
            raise Refused("NSE lists this day: change it to a full trading day instead")
        s.delete(row)
        s.commit()


def overview() -> dict[str, Any]:
    now = today()
    with session() as s:
        rows = s.exec(select(CalendarDay).where(CalendarDay.day >= now).order_by(col(CalendarDay.day))).all()
    return {"today": now, "open_today": has_session(now), "next_trading_day": next_trading_day(now), "days": [r.model_dump() for r in rows]}
