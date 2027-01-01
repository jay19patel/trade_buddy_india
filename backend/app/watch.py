"""The watchlist: stocks the owner follows, and a price alert either way. Prices are looked at live while
FYERS is logged in, and against the day's high and low every evening, so an alert is late but not lost."""

from __future__ import annotations

import logging
import time
from datetime import date, datetime
from typing import Any

from sqlmodel import col, select, update

from app import plans, settings
from app.brokers import account
from app.core.db import session
from app.core.events import publish
from app.core.models import EquityDay, Metric, Security, Watch
from app.errors import BrokerError, NotFound, Refused
from app.market import calendar
from app.market.calendar import IST
from app.notify import notifier

log = logging.getLogger(__name__)
MOST = 50  # what FYERS answers in one request
EVERY = 15.0  # seconds
NUMBERS = ("name", "industry", "close", "change_1d", "ret_1m", "rsi", "rs", "from_high", "volume_ratio", "surveillance")


def _get(symbol: str) -> Watch:
    with session() as s:
        w = s.get(Watch, symbol)
    if w is None:
        raise NotFound(f"{symbol} is not on the watchlist")
    return w


def rows() -> list[dict[str, Any]]:
    with session() as s:
        found = s.exec(select(Watch, Metric).join(Metric, col(Metric.symbol) == col(Watch.symbol), isouter=True).order_by(Watch.symbol)).all()
    return [w.model_dump() | {k: getattr(m, k, None) for k in NUMBERS} for w, m in found]


def add(symbol: str) -> None:
    symbol = symbol.strip().upper()
    with session() as s:
        if s.get(Security, symbol) is None:
            raise NotFound(f"no stock or ETF is called {symbol!r} at NSE: use its NSE symbol")
        if s.get(Watch, symbol):
            raise Refused(f"{symbol} is on the watchlist already")
        if len(s.exec(select(Watch.symbol)).all()) >= MOST:
            raise Refused(f"the watchlist holds {MOST} stocks at most: remove one first")
        s.add(Watch(symbol=symbol, added=time.time()))
        s.commit()


def remove(symbol: str) -> None:
    w = _get(symbol)
    with session() as s:
        s.delete(w)
        s.commit()


def save(symbol: str, note: str, above: float | None, below: float | None) -> None:
    w = _get(symbol)
    with session() as s:
        m = s.get(Metric, symbol)
        fresh = w.last if w.last_at and datetime.fromtimestamp(w.last_at, IST).date() == calendar.today() else None
        now = fresh or (m.close if m else None)
        if now and above is not None and above != w.above and above <= now:
            raise Refused(f"the price is ₹{now:,.2f} already: the upper alert must be above it")
        if now and below is not None and below != w.below and below >= now:
            raise Refused(f"the price is ₹{now:,.2f} already: the lower alert must be below it")
        changed = {"set_at": time.time()} if (above, below) != (w.above, w.below) else {}
        s.exec(update(Watch).where(col(Watch.symbol) == symbol).values(note=note, above=above, below=below, **changed))
        s.commit()


def _check(w: Watch, low: float, high: float, when: str) -> None:
    """Tell of each level reached, once: whoever clears it is the one who tells."""
    for name, level, reached in (("above", w.above, w.above is not None and high >= w.above), ("below", w.below, w.below is not None and low <= w.below)):
        if not reached:
            continue
        text = f"{w.symbol} {'rose to' if name == 'above' else 'fell to'} ₹{level:,.2f} {when}"
        with session() as s:
            column = col(getattr(Watch, name))
            won = s.exec(update(Watch).where(col(Watch.symbol) == w.symbol, column == level).values({name: None, "hit": text, "hit_at": time.time()})).rowcount
            s.commit()
        if won:
            publish("TradeAlert", f"Watchlist: {text}")
            notifier.send(settings.load(), f"Watchlist: {w.symbol}", f"{text}." + (f"\nYour note: {w.note}" if w.note else ""))


def look(feed: Any, now: datetime) -> None:
    """One look at the live prices. Without a FYERS login nothing is done: the evening checks."""
    hours = calendar.hours(now.date())
    if hours is None or not hours.opens <= now.time() < hours.closes:
        return
    with session() as s:
        watched = s.exec(select(Watch)).all()
    names = {plans.ticker(w.symbol): w for w in watched}
    if not names:
        return
    try:
        got = feed.quotes(sorted(names), now)
    except BrokerError as exc:
        account.heard(exc)
        return
    for name, (q, _) in got.items():
        w = names[name]
        with session() as s:
            s.exec(update(Watch).where(col(Watch.symbol) == w.symbol).values(last=q.price, last_at=now.timestamp()))
            s.commit()
        _check(w, q.price, q.price, f"at {now:%H:%M}")


def loop(feed: Any) -> None:
    while True:
        try:
            look(feed, datetime.now(IST))
        except Exception:
            log.exception("watchlist_look_failed")
        time.sleep(EVERY)


def evening(day: date) -> None:
    """The day's range against the levels; only its close against one set after that day's trading began."""
    # shortcut: a split on this day looks like a fall, so its lower alert is told; adjust the levels if that is a nuisance.
    hours = calendar.hours(day)
    with session() as s:
        found = s.exec(select(Watch, EquityDay).join(EquityDay, col(EquityDay.symbol) == col(Watch.symbol)).where(EquityDay.day == day)).all()
    for w, d in found:
        at = datetime.fromtimestamp(w.set_at or 0, IST)
        if at.date() > day:
            continue
        whole = at.date() < day or (hours is not None and at.time() < hours.opens)
        _check(w, d.low if whole else d.close, d.high if whole else d.close, f"on {day:%d %b}")
