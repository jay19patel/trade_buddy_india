"""The intraday strategy replayed on 5-minute candles from FYERS. Daily prices cannot say whether the stop
or the target came first within a day, so without these candles it stays "not validated".

Only the trades are stored. The rule on the NIFTY future is not replayed."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta
from datetime import time as clock

from sqlmodel import select

from app import settings
from app.backtest import engine
from app.brokers import account, fyers
from app.core.db import session
from app.core.models import IndexMember
from app.errors import BrokerError
from app.market import calendar
from app.market.calendar import IST
from app.nse.sync import last_trading_day
from app.nse.validate import UNIVERSE
from app.research import prices
from app.strategies.base import Context, Decision
from app.strategies.registry import classes
from app.triggers import AVERAGE_OF, Candle

DAYS = 360  # FYERS' free plan gives a year
WINDOW_DAYS = 95
SINCE, UNTIL = clock(9, 30), clock(14, 30)
VOLUME_X = 1.5


def follow(candles: Sequence[Candle], day: date, d: Decision, out_by: clock) -> tuple[float, float, str] | None:
    """(entry, exit, why) on `day`, by the plan's own rule: bought at the open of the candle after one that
    closed above the level on volume. None: not entered. `candles` run from before the day."""
    assert d.entry and d.high and d.stop and d.target
    whens = [datetime.fromtimestamp(c[0], IST) for c in candles]
    today = [i for i, w in enumerate(whens) if w.date() == day]
    if not today or not d.stop < candles[today[0]][1] <= d.high:
        return None  # a gap past the zone is skipped, as live
    entry = None
    for i in today:
        _, opened, high, low, _, _ = candles[i]
        if entry is None:
            before = candles[max(0, i - 1 - AVERAGE_OF):i - 1]
            signal = (
                i - 1 >= today[0] and len(before) == AVERAGE_OF and whens[i - 1].time() >= SINCE and whens[i].time() <= UNTIL
                and candles[i - 1][4] > d.entry and candles[i - 1][5] > VOLUME_X * sum(c[5] for c in before) / AVERAGE_OF
            )
            if not signal or not d.entry <= opened <= d.high:
                if low <= d.stop:
                    return None  # fell to the stop before it was bought
                continue
            entry = opened
        if whens[i].time() >= out_by:
            return entry, opened, "time"
        if low <= d.stop:
            return entry, min(opened, d.stop), "stop"
        if high >= d.target:
            return entry, max(opened, d.target), "target"
    return None if entry is None else (entry, candles[today[-1]][4], "time")


def run(progress: Callable[[str], None] = lambda _: None) -> str:
    end = last_trading_day()
    hours, now = calendar.hours(calendar.today()), datetime.now(IST).time()
    if end is None:
        return "intraday: no market data yet"
    if hours and hours.opens <= now < hours.closes:
        return "intraday: not while the market is open, as it uses the same allowance of prices"
    s_ = settings.load()
    out_by, since = clock.fromisoformat(s_.intraday_exit), end - timedelta(days=DAYS)
    with session() as s:
        # shortcut: today's Nifty 500, so a stock that has since left it is not replayed; keep old member lists to fix it.
        names = sorted(s.exec(select(IndexMember.symbol).where(IndexMember.index_name == UNIVERSE)).all())
    bars = prices.load(since - timedelta(days=150), names)
    done = []
    for cls in [c for c in classes().values() if c.horizon == "intraday"]:
        strategy, rows = cls(), []
        for n, symbol in enumerate(names):
            b = bars.get(symbol, [])
            signals = {}
            for i in range(engine.WARM_UP, len(b) - 1):
                if b[i].day >= since and b[i].turnover_cr >= s_.min_turnover_cr and (d := strategy.decide(Context(symbol, b[max(0, i + 1 - engine.WINDOW):i + 1]))).side:
                    signals[b[i + 1].day] = (b[i], d)
            if not signals:
                continue
            try:
                candles = _candles(symbol, sorted(signals))
            except BrokerError as exc:
                account.heard(exc)
                if isinstance(exc, fyers.NotConnected | fyers.RateLimited):
                    return f"intraday: not replayed, the last result is kept: {exc}"
                continue
            for day, (bar, d) in signals.items():
                before = [c for c in candles if datetime.fromtimestamp(c[0], IST).date() <= bar.day]
                # A split since: the two price series must be on the same footing.
                if not before or abs(before[-1][4] / bar.close - 1) > 0.02:
                    continue
                if found := follow(candles, day, d, out_by):
                    rows.append({"strategy": strategy.name, "version": strategy.version, "symbol": symbol, "day": bar.day, "entry": found[0], "stop": d.stop,
                                 "exit": found[1], "exit_day": day, "reason": found[2]})
            progress(f"intraday: {n + 1} of {len(names)} stocks")
        engine.save(strategy.name, rows, "The NIFTY future's rule is not in this test, and only today's Nifty 500 is.")
        done.append(f"{len(rows)} past trades of {strategy.name}")
    return ", ".join(done)


def _candles(symbol: str, days: list[date]) -> list[Candle]:
    """Around these days only, in as few requests as cover them."""
    out: list[Candle] = []
    with account.client(pause=fyers.DATA_PAUSE_SECONDS) as api:
        while days:
            start = days[0] - timedelta(days=5)  # the sessions before, for the average volume
            end = start + timedelta(days=WINDOW_DAYS)
            inside = [d for d in days if d <= end]
            have = out[-1][0] if out else 0
            out += [c for c in api.candles(f"NSE:{symbol}-EQ", 5, start, inside[-1]) if c[0] > have]
            days = days[len(inside):]
    return out
